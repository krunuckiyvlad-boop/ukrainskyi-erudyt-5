"""Flask + Flask-SocketIO: лише мережевий шар. Правила — у game.py та rooms.py."""
import os
import threading

from flask import Flask, jsonify, request, send_from_directory
from flask_socketio import SocketIO

from dictionary import Dictionary
from game import PREMIUMS, VALUES, MoveError
from rooms import RoomManager

ROOT = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or os.urandom(32)
socketio = SocketIO(app, async_mode="threading", max_http_buffer_size=20_000)

dictionary = Dictionary()
manager = RoomManager(dictionary)
sessions = {}  # sid -> (код кімнати, токен)
sessions_lock = threading.Lock()
_ticker_started = False


# ---------- HTTP (віддаємо лише перелічені файли) ----------
@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/<any('style.css', 'script.js'):name>")
def asset(name):
    return send_from_directory(ROOT, name)


@app.get("/config")
def config():
    return jsonify(
        premiums=[[r, c, k] for (r, c), k in PREMIUMS.items()],
        values=VALUES, dictionary=dictionary.meta)


@app.get("/health")
def health():
    return "ok"


# ---------- допоміжне ----------
def broadcast(room):
    # викликається під room.lock, тому стани надходять по черзі
    for seat, player in enumerate(room.players):
        state = room.state(seat)
        for sid in list(player["sids"]):
            socketio.emit("state", state, to=sid)


def ticker():
    while True:
        socketio.sleep(0.5)
        for room in manager.all():
            try:
                with room.lock:
                    if room.tick():
                        broadcast(room)
            except Exception:
                app.logger.exception("Помилка таймера")


def detach(sid):
    with sessions_lock:
        session = sessions.pop(sid, None)
    if not session:
        return
    try:
        room = manager.get(session[0])
    except MoveError:
        return
    with room.lock:
        for p in room.players:
            p["sids"].discard(sid)
        broadcast(room)


def attach(room, seat):
    sid = request.sid
    token = room.players[seat]["token"]
    room.players[seat]["sids"].add(sid)
    with sessions_lock:
        sessions[sid] = (room.code, token)
    return {"ok": True, "code": room.code, "token": token}


def current_session():
    with sessions_lock:
        session = sessions.get(request.sid)
    if not session:
        raise MoveError("З'єднання втрачено. Оновіть сторінку.")
    room = manager.get(session[0])
    return room, session[1]


def handler(event):
    """Реєструє подію; відповідь повертається клієнту як acknowledgement."""
    def wrap(fn):
        def inner(data=None):
            try:
                return fn(data if isinstance(data, dict) else {})
            except MoveError as e:
                return {"ok": False, "error": str(e)}
            except Exception:
                app.logger.exception("Помилка в події %s", event)
                return {"ok": False, "error": "Внутрішня помилка сервера."}
        socketio.on_event(event, inner)
        return inner
    return wrap


# ---------- події ----------
@socketio.on("connect")
def on_connect(auth=None):
    global _ticker_started
    with sessions_lock:
        if not _ticker_started:
            _ticker_started = True
            socketio.start_background_task(ticker)


@socketio.on("disconnect")
def on_disconnect(*args):
    detach(request.sid)


@handler("create")
def on_create(data):
    detach(request.sid)
    room = manager.create(data.get("size"), data.get("timer"), data.get("minutes"))
    with room.lock:
        reply = attach(room, room.add_player(data.get("name")))
        broadcast(room)
    return reply


@handler("join")
def on_join(data):
    room = manager.get(data.get("code"))
    detach(request.sid)
    with room.lock:
        seat = room.seat_by_token(data.get("token"))
        if seat is None:
            seat = room.add_player(data.get("name"))
        reply = attach(room, seat)
        broadcast(room)
    return reply


@handler("resume")
def on_resume(data):
    room = manager.get(data.get("code"))
    detach(request.sid)
    with room.lock:
        seat = room.seat_by_token(data.get("token"))
        if seat is None:
            raise MoveError("Не вдалося відновити місце в кімнаті.")
        reply = attach(room, seat)
        broadcast(room)
    return reply


@handler("leave")
def on_leave(data):
    room, token = current_session()
    with room.lock:
        seat = room.seat_by_token(token)
        if seat is not None and not room.game:
            room.leave_lobby(seat)
    detach(request.sid)
    return {"ok": True}


@handler("preview")
def on_preview(data):
    room, token = current_session()
    with room.lock:
        seat = room.seat_by_token(token)
        if seat is None or not room.game:
            raise MoveError("Гра ще не почалася.")
        return {"ok": True, "result": room.game.preview(seat, data.get("tiles"))}


@handler("action")
def on_action(data):
    room, token = current_session()
    with room.lock:
        seat = room.seat_by_token(token)
        if seat is None:
            raise MoveError("Вас немає в цій кімнаті.")
        try:
            room.act(seat, data.get("type"), data.get("turn"), data.get("tiles"))
        finally:
            broadcast(room)  # таймер міг спрацювати навіть при відхиленому ході
    return {"ok": True}


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
                 allow_unsafe_werkzeug=True)
