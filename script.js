"use strict";
(() => {
  const $ = (s) => document.querySelector(s);
  const el = (tag, props = {}, ...kids) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids.filter((k) => k !== null && k !== ""));
    return node;
  };
  const LETTERS = "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя'".split("");

  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* приватний режим */ } },
    del(k) { try { localStorage.removeItem(k); } catch { /* приватний режим */ } },
  };

  const socket = io();
  let config = { premiums: [], values: {}, dictionary: {} };
  const premiums = new Map();
  let S = null;            // останній стан із сервера
  let received = 0;        // коли він прийшов (для годинника)
  let session = null;      // {code, token}
  let rack = [];           // {id, l, pos: null | {r, c}, as: літера на полі}
  let selected = null;
  let nextId = 1;
  let busy = false;
  let drag = null;
  let lastTap = { id: null, at: 0 };
  let zoom = 1;
  let previewTimer = 0;
  let previewSeq = 0;
  let shownResult = false;

  // ---------- мережа ----------
  function send(event, data, done) {
    if (!socket.connected) { toast("Немає з'єднання із сервером."); return; }
    socket.timeout(10000).emit(event, data, (err, reply) => {
      if (err) reply = { ok: false, error: "Сервер не відповідає. Спробуйте ще раз." };
      done(reply);
    });
  }
  const fail = (reply) => { if (!reply.ok) toast(reply.error); return !reply.ok; };

  function enter(reply) {
    session = { code: reply.code, token: reply.token };
    store.set("erudyt:" + reply.code, reply.token);
    history.replaceState(null, "", "?room=" + reply.code);
  }

  function resume() {
    const code = (session && session.code) || new URLSearchParams(location.search).get("room");
    if (!code) return;
    const token = (session && session.token) || store.get("erudyt:" + code.toUpperCase());
    if (!token) { $("#code").value = code.toUpperCase(); $("#create-box").hidden = true; return; }
    send("resume", { code, token }, (reply) => {
      if (reply.ok) enter(reply);
      else { toast(reply.error); store.del("erudyt:" + code.toUpperCase()); goHome(); }
    });
  }

  socket.on("connect", () => { $("#offline").hidden = true; busy = false; resume(); });
  socket.on("disconnect", () => { $("#offline").hidden = false; });
  socket.on("connect_error", () => { $("#offline").hidden = false; });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !socket.connected) socket.connect(); // Safari після фону
  });

  socket.on("state", (state) => {
    if (session && state.code !== session.code) return;
    const turnChanged = !S || S.turn !== state.turn || S.code !== state.code;
    if (!S || S.code !== state.code) { rack = []; shownResult = false; }
    S = state;
    received = performance.now();
    if (S.rack) syncRack(turnChanged);
    if (turnChanged) { selected = null; cancelDrag(); if ($("#dialog").dataset.kind === "turn") closeDialog(); }
    if (!drag) render();
    if (turnChanged) requestPreview();
  });

  // Зберігає порядок фішок на підставці й чернетку ходу між оновленнями.
  function syncRack(turnChanged) {
    const pool = [...S.rack];
    rack = rack.filter((t) => {
      if (t.pos && S.board[t.pos.r][t.pos.c]) return false;
      const i = pool.indexOf(t.l);
      if (i < 0) return false;
      pool.splice(i, 1);
      return true;
    });
    for (const l of pool) rack.push({ id: nextId++, l, pos: null, as: null });
    if (turnChanged && !myTurn()) rack.forEach(unplace);
  }

  const myTurn = () => !!S && S.status === "playing" && S.current === S.you;
  const drafts = () => rack.filter((t) => t.pos);
  const draftAt = (r, c) => rack.find((t) => t.pos && t.pos.r === r && t.pos.c === c);
  const byId = (id) => rack.find((t) => t.id === id);
  const payload = () => drafts().map((t) => ({ r: t.pos.r, c: t.pos.c, l: t.as, b: t.l === "*" }));
  function unplace(t) { t.pos = null; t.as = null; }

  // ---------- чернетка ходу ----------
  function changed() { selected = null; render(); requestPreview(); }

  function placeOnBoard(id, r, c) {
    const t = byId(id);
    if (!t) return;
    if (!myTurn()) { toast("Виставляти фішки можна лише у свій хід."); render(); return; }
    if (S.board[r][c]) { render(); return; }
    const other = draftAt(r, c);
    if (other === t) { render(); return; }
    const move = () => {
      if (other) { // обмін місцями або повернення на підставку
        if (t.pos) other.pos = t.pos; else unplace(other);
      }
      t.pos = { r, c };
      changed();
    };
    if (t.l === "*" && !t.as) {
      const turn = S.turn;
      pickLetter((letter) => {
        if (S.turn !== turn || S.board[r][c]) return;
        t.as = letter; move();
      });
      render();
    } else {
      t.as = t.as || t.l;
      move();
    }
  }

  function returnToRack(id, index) {
    const t = byId(id);
    if (!t) return;
    unplace(t);
    if (index !== undefined) {
      const visible = rack.filter((x) => !x.pos && x !== t);
      const before = visible[index];
      rack.splice(rack.indexOf(t), 1);
      rack.splice(before ? rack.indexOf(before) : rack.length, 0, t);
    }
    changed();
  }

  function requestPreview() {
    clearTimeout(previewTimer);
    const seq = ++previewSeq;
    const box = $("#preview");
    if (!drafts().length) { box.textContent = ""; return; }
    previewTimer = setTimeout(() => send("preview", { tiles: payload() }, (reply) => {
      if (seq !== previewSeq) return;
      box.textContent = reply.ok
        ? reply.result.words.map((w) => `${w.word.toUpperCase()} ${w.score}`).join(" · ")
          + (reply.result.bingo ? " · бонус 50" : "") + ` = ${reply.result.total} (до перевірки словником)`
        : reply.error;
    }), 250);
  }

  function act(type, tiles) {
    if (busy || !S) return;
    busy = true;
    renderButtons();
    send("action", { type, tiles, turn: S.turn }, (reply) => {
      busy = false;
      renderButtons();
      if (fail(reply)) return;
      const mine = [...(S.history || [])].reverse().find((h) => h.player === S.you);
      if (type === "play" && mine && mine.type === "play" && S.status !== "over") showMove(mine);
    });
  }

  // ---------- відображення ----------
  function show(id) {
    for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== id;
  }
  function goHome() {
    session = null; S = null; rack = [];
    history.replaceState(null, "", location.pathname);
    $("#create-box").hidden = false;
    closeDialog();
    show("home");
  }

  function render() {
    if (!S) return;
    if (S.status === "waiting") { renderLobby(); return; }
    show("game");
    renderScores();
    renderBoard();
    renderRack();
    renderHistory();
    renderButtons();
    $("#exchange").title = "Обміняти фішки; у дужках — скільки лишилося в мішечку";
    $("#turn-info").textContent = S.status === "over" ? "Партію завершено"
      : myTurn() ? "Ваш хід!" : "Ходить " + S.players[S.current].name;
    document.title = (myTurn() ? "● Ваш хід — " : "") + "Український Ерудит";
    if (S.result && !shownResult) { shownResult = true; showResult(); }
  }

  function renderLobby() {
    show("lobby");
    $("#lobby-code").textContent = S.code;
    const timer = { off: "без таймера", turn: `${S.timer.minutes} хв на хід`, bank: `${S.timer.minutes} хв на партію кожному` };
    $("#lobby-info").textContent = `Чекаємо гравців: ${S.players.length} з ${S.size}, ${timer[S.timer.mode]}.`;
    $("#invite").value = `${location.origin}${location.pathname}?room=${S.code}`;
    $("#lobby-players").replaceChildren(...S.players.map((p, i) =>
      el("li", { textContent: p.name + (i === S.you ? " (ви)" : "") + (p.online ? "" : " — не в мережі") })));
  }

  const formatTime = (sec) => {
    const s = Math.ceil(sec);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };

  function renderScores() {
    const n = S.players.length;
    $("#scores").replaceChildren(...S.players.map((p, i) => {
      const active = S.status === "playing" && S.current === i;
      let place = "";
      if (S.status === "playing" && !p.out && !active) {
        let ahead = 0;
        for (let j = S.current; j !== i; j = (j + 1) % n) if (!S.players[j].out) ahead++;
        place = ahead === 1 ? "наступний" : `черга: ${ahead}-й`;
      }
      const status = p.out === "resigned" ? "здався" : p.out === "time" ? "час вийшов"
        : !p.online ? "не в мережі" : active ? "ходить" : place;
      const meta = el("span", { className: "meta" }, `фішок: ${p.tiles} ${status ? "· " + status : ""} `);
      if (p.time !== null) {
        const clock = el("span", { className: "clock" });
        clock.dataset.seat = i;
        meta.append(clock);
      }
      return el("li", { className: (active ? "active " : "") + (p.out ? "out" : "") },
        el("span", { className: "name", textContent: p.name + (i === S.you ? " (ви)" : "") }),
        el("span", { className: "points", textContent: p.score }), meta);
    }));
    tickClocks();
  }

  function tickClocks() {
    if (!S) return;
    for (const node of document.querySelectorAll(".clock")) {
      const i = Number(node.dataset.seat);
      let left = S.players[i].time;
      const running = S.status === "playing" && S.current === i;
      if (S.timer.mode === "turn" && !running) { node.textContent = ""; continue; }
      if (running) left = Math.max(0, left - (performance.now() - received) / 1000);
      node.textContent = "⏱ " + formatTime(left);
      node.classList.toggle("low", running && left <= 20);
    }
  }
  setInterval(tickClocks, 250);

  function tileNode(letter, blank, extra = "") {
    return el("div", { className: `tile ${blank ? "blank" : ""} ${extra}` },
      letter === "*" ? "★" : letter, el("sub", { textContent: blank ? "0" : config.values[letter] }));
  }

  function renderBoard() {
    const lastPlay = [...S.history].reverse().find((h) => h.type === "play");
    const last = new Set(lastPlay ? lastPlay.cells.map(String) : []);
    const names = { DL: "2Л", TL: "3Л", DW: "2С", TW: "3С" };
    const cells = [];
    for (let r = 0; r < 15; r++) {
      for (let c = 0; c < 15; c++) {
        const bonus = premiums.get(r + "," + c);
        const center = r === 7 && c === 7;
        const cell = el("div", { className: `cell ${bonus || ""} ${center ? "center" : ""}` });
        cell.dataset.r = r;
        cell.dataset.c = c;
        const fixed = S.board[r][c];
        const draft = draftAt(r, c);
        if (fixed) {
          cell.append(tileNode(fixed.l, fixed.b, last.has(`${r},${c}`) ? "last" : ""));
        } else if (draft) {
          const node = tileNode(draft.as, draft.l === "*", "draft" + (selected === draft.id ? " selected" : ""));
          node.dataset.id = draft.id;
          cell.append(node);
        } else {
          cell.textContent = center ? "★" : names[bonus] || "";
        }
        cells.push(cell);
      }
    }
    $("#board").replaceChildren(...cells);
  }

  function renderRack() {
    $("#rack").replaceChildren(...rack.filter((t) => !t.pos).map((t) => {
      const node = tileNode(t.l, t.l === "*", selected === t.id ? "selected" : "");
      node.dataset.id = t.id;
      return node;
    }));
  }

  function renderButtons() {
    if (!S || S.status === "waiting") return;
    const turn = myTurn() && !busy;
    $("#play").disabled = !turn || !drafts().length;
    $("#pass").disabled = !turn;
    $("#exchange").disabled = !turn || S.bag < 7;
    $("#recall").disabled = !drafts().length;
    $("#shuffle").disabled = !rack.length;
    $("#exchange").textContent = `Обмін (${S.bag})`;
  }

  function describe(h) {
    const name = S.players[h.player].name;
    if (h.type === "play") return `${name}: +${h.total}`;
    return `${name}: ` + {
      exchange: `обмін фішок (${h.count})`, pass: "пропуск ходу", timeout: "час на хід вийшов",
      flag: "вичерпано час на партію", resign: "здався",
    }[h.type];
  }
  const wordDetail = (w) => `${w.word.toUpperCase()}: `
    + w.parts.map((p) => p.l.toUpperCase() + " " + p.base
      + (p.bonus === "DL" ? "×2" : p.bonus === "TL" ? "×3" : "")).join(" + ")
    + (w.multiplier > 1 ? `, слово ×${w.multiplier}` : "") + ` = ${w.score}`;
  const moveDetails = (h) => [...h.words.map(wordDetail), ...(h.bingo ? ["Усі 7 фішок: +50"] : [])];

  function renderHistory() {
    $("#history").replaceChildren(...[...S.history].reverse().map((h) =>
      el("li", {}, el("b", { textContent: describe(h) }),
        ...(h.type === "play" ? moveDetails(h).map((d) => el("small", { textContent: d })) : []))));
  }

  // ---------- вікна ----------
  function openDialog(title, body, buttons, kind = "info") {
    const d = $("#dialog");
    d.dataset.kind = kind;
    $("#dialog-title").textContent = title;
    $("#dialog-body").replaceChildren(...body);
    $("#dialog-actions").replaceChildren(...buttons.map(([label, fn, primary]) => {
      const b = el("button", { className: "btn" + (primary ? " primary" : ""), textContent: label, type: "button" });
      b.onclick = () => { if (!fn || fn() !== false) { if (d.dataset.kind === kind) closeDialog(); } };
      return b;
    }));
    if (!d.open) d.showModal();
  }
  function closeDialog() { const d = $("#dialog"); d.dataset.kind = ""; if (d.open) d.close(); }

  function pickLetter(done) {
    const grid = el("div", { className: "picker" }, ...LETTERS.map((l) => {
      const b = el("button", { className: "tile", textContent: l, type: "button" });
      b.onclick = () => { closeDialog(); done(l); };
      return b;
    }));
    openDialog("Яку літеру замінює зірочка?", [grid], [["Скасувати"]], "turn");
  }

  function showMove(h) {
    openDialog(`Ваш хід: +${h.total}`, moveDetails(h).map((d) => el("p", { textContent: d })), [["Добре", null, true]]);
  }

  function showResult() {
    const rows = S.players.map((p, i) => ({ p, i, adj: S.result.adjustments[i] }))
      .sort((a, b) => b.p.score - a.p.score);
    const table = el("table", {},
      el("tr", {}, ...["Гравець", "Залишки", "Разом"].map((t) => el("th", { textContent: t }))),
      ...rows.map((x) => el("tr", {}, ...[x.p.name, (x.adj > 0 ? "+" : "") + x.adj, x.p.score]
        .map((t) => el("td", { textContent: t })))));
    const winners = S.result.winners.map((i) => S.players[i].name);
    openDialog(winners.length > 1 ? `Нічия: ${winners.join(", ")}` : `Переміг гравець ${winners[0]}!`,
      [el("p", { textContent: S.result.reason }), table],
      [["Переглянути поле"], ["Нова гра", () => { leave(); }, true]]);
  }

  function showExchange() {
    const chosen = new Set();
    const grid = el("div", { className: "picker" }, ...rack.map((t) => {
      const b = el("button", { className: "tile", textContent: t.l === "*" ? "★" : t.l, type: "button" });
      b.onclick = () => {
        chosen.has(t) ? chosen.delete(t) : chosen.add(t);
        b.classList.toggle("selected", chosen.has(t));
      };
      return b;
    }));
    openDialog("Які фішки обміняти? Хід буде пропущено.", [grid], [["Скасувати"], ["Обміняти", () => {
      if (!chosen.size) { toast("Виберіть хоча б одну фішку."); return false; }
      rack.forEach(unplace);
      act("exchange", [...chosen].map((t) => t.l));
    }, true]], "turn");
  }

  let toastTimer = 0;
  function toast(text) {
    const t = $("#toast");
    // у відкритому модальному вікні повідомлення має бути всередині нього
    ($("#dialog").open ? $("#dialog") : document.body).append(t);
    t.textContent = text;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 4500);
  }

  function leave() {
    if (session) {
      store.del("erudyt:" + session.code);
      send("leave", {}, () => {});
    }
    goHome();
  }

  // ---------- перетягування (миша та палець через Pointer Events) ----------
  const dropTarget = (x, y) => {
    const node = document.elementFromPoint(x, y);
    return node && { cell: node.closest("#board .cell"), rack: node.closest("#rack") };
  };

  document.addEventListener("pointerdown", (e) => {
    if (drag || !e.isPrimary || e.button > 0) return;
    const node = e.target.closest("#rack .tile, #board .tile.draft");
    if (!node) return;
    e.preventDefault();
    drag = { id: Number(node.dataset.id), node, x: e.clientX, y: e.clientY, ghost: null, pointer: e.pointerId };
  });

  document.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.pointer) return;
    if (!drag.ghost) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 8) return;
      drag.ghost = drag.node.cloneNode(true);
      drag.ghost.classList.add("ghost");
      drag.ghost.classList.remove("selected", "draft");
      document.body.append(drag.ghost);
      drag.node.classList.add("dragging");
    }
    // фішка піднята над пальцем, тож ціль теж трохи вище точки дотику
    drag.dropY = e.clientY - (e.pointerType === "touch" ? 28 : 0);
    drag.ghost.style.left = e.clientX + "px";
    drag.ghost.style.top = e.clientY + (e.pointerType === "touch" ? 0 : 20) + "px";
    document.querySelector(".cell.over")?.classList.remove("over");
    dropTarget(e.clientX, drag.dropY)?.cell?.classList.add("over");
  });

  function cancelDrag() {
    if (!drag) return;
    drag.ghost?.remove();
    drag = null;
  }

  document.addEventListener("pointerup", (e) => {
    if (!drag || e.pointerId !== drag.pointer) return;
    const d = drag;
    const target = d.ghost ? dropTarget(e.clientX, d.dropY ?? e.clientY) : null;
    const onRack = d.ghost && (target?.rack || dropTarget(e.clientX, e.clientY)?.rack);
    cancelDrag();
    if (d.ghost) {
      if (onRack) {
        const slots = [...document.querySelectorAll("#rack .tile")].filter((n) => Number(n.dataset.id) !== d.id);
        const index = slots.filter((n) => { const b = n.getBoundingClientRect(); return b.left + b.width / 2 < e.clientX; }).length;
        returnToRack(d.id, index);
      } else if (target?.cell) {
        placeOnBoard(d.id, Number(target.cell.dataset.r), Number(target.cell.dataset.c));
      } else render();
      return;
    }
    tap(d.id);
  });

  document.addEventListener("pointercancel", () => { cancelDrag(); render(); });

  function tap(id) {
    const t = byId(id);
    if (!t) return;
    const now = performance.now();
    const double = lastTap.id === id && now - lastTap.at < 450;
    lastTap = { id, at: now };
    if (double && t.pos) { returnToRack(id); return; }
    selected = selected === id && !t.pos ? null : id;
    render();
  }

  // натискання на порожню клітинку або підставку переносить вибрану фішку
  $("#board").addEventListener("click", (e) => {
    const cell = e.target.closest(".cell");
    if (cell && !cell.firstElementChild && selected !== null) {
      placeOnBoard(selected, Number(cell.dataset.r), Number(cell.dataset.c));
    }
  });
  $("#rack").addEventListener("click", (e) => {
    if (e.target.id === "rack" && selected !== null && byId(selected)?.pos) returnToRack(selected);
  });

  // ---------- масштаб ----------
  function setZoom(value) {
    const box = $("#board-scroll");
    const next = Math.min(2.4, Math.max(1, value));
    const k = next / zoom;
    const cx = box.scrollLeft + box.clientWidth / 2;
    const cy = box.scrollTop + box.clientHeight / 2;
    zoom = next;
    $("#board").style.setProperty("--zoom", zoom);
    box.scrollLeft = cx * k - box.clientWidth / 2;
    box.scrollTop = cy * k - box.clientHeight / 2;
  }
  $("#zoom-in").onclick = () => setZoom(zoom + 0.4);
  $("#zoom-out").onclick = () => setZoom(zoom - 0.4);
  let pinch = null;
  const spread = (e) => Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
  $("#board-scroll").addEventListener("touchstart", (e) => {
    if (e.touches.length === 2) { cancelDrag(); pinch = { d: spread(e), z: zoom }; }
  }, { passive: true });
  $("#board-scroll").addEventListener("touchmove", (e) => {
    if (pinch && e.touches.length === 2) { e.preventDefault(); setZoom(pinch.z * spread(e) / pinch.d); }
  }, { passive: false });
  $("#board-scroll").addEventListener("touchend", () => { pinch = null; });
  document.addEventListener("gesturestart", (e) => { if (e.target.closest?.("#board-scroll")) e.preventDefault(); });

  // ---------- кнопки ----------
  const playerName = () => {
    const name = $("#name").value.trim();
    store.set("erudyt:name", name);
    return name;
  };
  $("#name").value = store.get("erudyt:name") || "";

  document.querySelectorAll("input[name=timer]").forEach((radio) => radio.addEventListener("change", () => {
    $("#minutes-box").hidden = radio.value === "off";
    $("#minutes").value = radio.value === "bank" ? 25 : 3;
    $("#minutes-label").textContent = radio.value === "bank" ? "Хвилин кожному на всю партію" : "Хвилин на один хід";
  }));

  function once(button, event, data) {
    button.disabled = true;
    if (!socket.connected) button.disabled = false;
    send(event, data, (reply) => { button.disabled = false; if (!fail(reply)) enter(reply); });
  }
  $("#create").onclick = () => {
    session = null;
    once($("#create"), "create", {
      name: playerName(),
      size: Number(document.querySelector("input[name=size]:checked").value),
      timer: document.querySelector("input[name=timer]:checked").value,
      minutes: Number($("#minutes").value),
    });
  };
  $("#join").onclick = () => {
    const code = $("#code").value.trim().toUpperCase();
    if (!code) { toast("Введіть код кімнати."); return; }
    session = null;
    once($("#join"), "join", { code, name: playerName(), token: store.get("erudyt:" + code) });
  };

  $("#share").onclick = async () => {
    const url = $("#invite").value;
    try {
      if (navigator.share) await navigator.share({ title: "Український Ерудит", url });
      else { await navigator.clipboard.writeText(url); toast("Посилання скопійовано."); }
    } catch (err) {
      if (err.name !== "AbortError") { $("#invite").select(); toast("Скопіюйте посилання вручну."); }
    }
  };
  $("#leave-lobby").onclick = leave;
  $("#play").onclick = () => act("play", payload());
  $("#pass").onclick = () => openDialog("Пропустити хід?", [], [["Ні"], ["Пропустити", () => { rack.forEach(unplace); changed(); act("pass"); }, true]], "turn");
  $("#exchange").onclick = showExchange;
  $("#recall").onclick = () => { rack.forEach(unplace); changed(); };
  $("#shuffle").onclick = () => {
    for (let i = rack.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [rack[i], rack[j]] = [rack[j], rack[i]];
    }
    render();
  };

  function showAbout() {
    const body = $("#about").content.cloneNode(true);
    body.querySelector(".dict-version").textContent = config.dictionary.version || "—";
    openDialog("Правила та словник", [body], [["Закрити", null, true]]);
  }
  document.querySelector(".about-open").onclick = showAbout;
  $("#menu").onclick = () => {
    const buttons = [["Закрити"], ["Правила", () => { showAbout(); return false; }]];
    if (S?.status === "playing" && !S.players[S.you].out) {
      buttons.push(["Здатися", () => {
        openDialog("Справді здатися?", [], [["Ні"], ["Так, здатися", () => { rack.forEach(unplace); act("resign"); }, true]]);
        return false;
      }]);
    } else {
      if (S?.result) buttons.push(["Результати", () => { showResult(); return false; }]);
      buttons.push(["На головну", () => { leave(); }]);
    }
    openDialog(`Кімната ${S?.code || ""}`, [], buttons);
  };

  fetch("/config").then((r) => r.json()).then((data) => {
    config = data;
    for (const [r, c, kind] of data.premiums) premiums.set(r + "," + c, kind);
    render();
  }).catch(() => toast("Не вдалося завантажити налаштування. Оновіть сторінку."));
})();
