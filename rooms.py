"""Кімнати, місця гравців, таймери. Не залежить від Flask."""
import re
import secrets
import threading
import time

from game import Game, MoveError

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_ROOMS = 500
IDLE_TTL = 12 * 3600


def clean_name(name):
    name = re.sub(r"\s+", " ", name if isinstance(name, str) else "").strip()
    return name[:20] or "Гравець"


class Room:
    def __init__(self, code, size, timer_mode, minutes, dictionary, clock=time.monotonic):
        self.code, self.size = code, size
        self.timer_mode, self.minutes = timer_mode, minutes
        self.dictionary, self.clock = dictionary, clock
        self.lock = threading.RLock()
        self.players = []  # {"name", "token", "sids": set()}
        self.game = None
        self.time_left = [minutes * 60.0] * size
        self.turn_started = None
        self.touched = clock()

    # --- гравці ---
    def add_player(self, name):
        if self.game or len(self.players) >= self.size:
            raise MoveError("У кімнаті немає вільних місць.")
        name = clean_name(name)
        taken = {p["name"] for p in self.players}
        base, n = name, 2
        while name in taken:
            name, n = f"{base} {n}", n + 1
        self.players.append({"name": name, "token": secrets.token_urlsafe(24), "sids": set()})
        if len(self.players) == self.size:
            self.start()
        return len(self.players) - 1

    def seat_by_token(self, token):
        for i, p in enumerate(self.players):
            if isinstance(token, str) and secrets.compare_digest(p["token"].encode(), token.encode()):
                return i
        return None

    def leave_lobby(self, seat):
        if not self.game:
            del self.players[seat]

    def start(self):
        self.game = Game(self.size, self.dictionary)
        self.turn_started = self.clock()

    # --- час ---
    def remaining(self, i):
        """Секунди, що лишилися гравцеві i; None — без таймера."""
        if self.timer_mode == "off":
            return None
        running = self.game and not self.game.over and self.game.current == i
        if self.timer_mode == "turn":
            left = self.minutes * 60.0
        else:
            left = self.time_left[i]
        if running:
            left -= self.clock() - self.turn_started
        return max(0.0, left)

    def tick(self):
        """Застосовує сплив часу. True, якщо стан змінився."""
        g = self.game
        if not g or g.over or self.timer_mode == "off":
            return False
        i = g.current
        if self.remaining(i) > 0:
            return False
        if self.timer_mode == "turn":
            g.skip(i, "timeout")
        else:
            self.time_left[i] = 0.0
            g.remove_player(i, "time")
        self.turn_started = self.clock()
        return True

    # --- дії ---
    def act(self, seat, action, turn, payload=None):
        """Хід гравця. turn — номер ходу, який бачив клієнт: захист від
        повторних і запізнілих запитів. Викликати під self.lock."""
        g = self.game
        if not g:
            raise MoveError("Гра ще не почалася.")
        self.tick()
        if g.over:
            raise MoveError("Партію завершено.")
        if action == "resign":
            actor, before = seat, g.current
            g.remove_player(actor, "resigned")
            if actor == before:
                self._charge(actor)
                self.turn_started = self.clock()
        else:
            if turn != g.turn or seat != g.current:
                raise MoveError("Зараз не ваш хід або стан гри вже змінився.")
            if action == "play":
                g.play(seat, payload)
            elif action == "exchange":
                g.exchange(seat, payload)
            elif action == "pass":
                g.skip(seat)
            else:
                raise MoveError("Невідома дія.")
            self._charge(seat)
            self.turn_started = self.clock()
        self.touched = self.clock()

    def _charge(self, i):
        if self.timer_mode == "bank":
            self.time_left[i] = max(0.0, self.time_left[i] - (self.clock() - self.turn_started))

    # --- стан для конкретного гравця (чужі фішки не передаються) ---
    def state(self, seat):
        g = self.game
        data = {
            "code": self.code, "size": self.size, "you": seat,
            "timer": {"mode": self.timer_mode, "minutes": self.minutes},
            "status": "waiting" if not g else ("over" if g.over else "playing"),
            "players": [{
                "name": p["name"], "online": bool(p["sids"]),
                "score": g.scores[i] if g else 0,
                "tiles": len(g.racks[i]) if g else 0,
                "out": g.out[i] if g else None,
                "time": self.remaining(i),
            } for i, p in enumerate(self.players)],
        }
        if g:
            data.update(board=g.board, rack=g.racks[seat], bag=len(g.bag),
                        current=g.current, turn=g.turn, history=g.history[-40:],
                        result=g.result)
        return data


class RoomManager:
    def __init__(self, dictionary):
        self.dictionary = dictionary
        self.rooms = {}
        self.lock = threading.Lock()

    def create(self, size, timer_mode, minutes):
        if size not in (2, 4) or timer_mode not in ("off", "turn", "bank"):
            raise MoveError("Некоректні налаштування.")
        if type(minutes) is not int or not 1 <= minutes <= 180:
            raise MoveError("Час має бути від 1 до 180 хвилин.")
        with self.lock:
            self._cleanup()
            if len(self.rooms) >= MAX_ROOMS:
                raise MoveError("Забагато кімнат. Спробуйте пізніше.")
            code = None
            while code is None or code in self.rooms:
                code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            room = self.rooms[code] = Room(code, size, timer_mode, minutes, self.dictionary)
            return room

    def get(self, code):
        room = self.rooms.get(code.strip().upper()) if isinstance(code, str) else None
        if not room:
            raise MoveError("Кімнату не знайдено. Можливо, сервер перезапускався.")
        return room

    def all(self):
        with self.lock:
            return list(self.rooms.values())

    def _cleanup(self):
        now = time.monotonic()
        for code, room in list(self.rooms.items()):
            if now - room.touched > IDLE_TTL and not any(p["sids"] for p in room.players):
                del self.rooms[code]
