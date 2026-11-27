"""Правила «Українського Ерудиту». Чиста логіка без мережі."""
import random

SIZE = 15
CENTER = 7
RACK_SIZE = 7
BINGO_BONUS = 50
BLANK = "*"

# літера: (кількість, бали); український набір на 104 фішки
TILES = {
    "о": (10, 1), "а": (8, 1), "и": (7, 1), "н": (7, 1), "е": (5, 1), "і": (5, 1),
    "т": (5, 1), "р": (5, 1), "в": (4, 1),
    "к": (4, 2), "с": (4, 2), "м": (4, 2), "д": (3, 2), "л": (3, 2), "п": (3, 2),
    "у": (3, 3),
    "з": (2, 4), "я": (2, 4), "б": (2, 4), "г": (2, 4),
    "ч": (1, 5), "х": (1, 5), "й": (1, 5), "ь": (1, 5),
    "ж": (1, 6), "ї": (1, 6), "ц": (1, 6), "ш": (1, 6),
    "ю": (1, 7),
    "є": (1, 8), "ф": (1, 8), "щ": (1, 8),
    "ґ": (1, 10), "'": (1, 10),
    BLANK: (2, 0),
}
VALUES = {k: v[1] for k, v in TILES.items()}

# класичне розташування бонусів: чверть поля, решта — симетрія
_QUARTER = {
    "TW": [(0, 0), (0, 7), (7, 0)],
    "DW": [(1, 1), (2, 2), (3, 3), (4, 4), (7, 7)],
    "TL": [(1, 5), (5, 1), (5, 5)],
    "DL": [(0, 3), (2, 6), (3, 0), (3, 7), (6, 2), (6, 6), (7, 3)],
}
PREMIUMS = {}
for _kind, _cells in _QUARTER.items():
    for _r, _c in _cells:
        for _rr in (_r, SIZE - 1 - _r):
            for _cc in (_c, SIZE - 1 - _c):
                PREMIUMS[(_rr, _cc)] = _kind


class MoveError(Exception):
    pass


def _inside(r, c):
    return 0 <= r < SIZE and 0 <= c < SIZE


def analyze(board, placements):
    """Перевіряє геометрію ходу та рахує всі утворені слова (без словника).

    board — 15x15, None або {"l": літера, "b": чи порожня фішка}.
    placements — [{"r", "c", "l", "b"}].
    """
    if not placements:
        raise MoveError("Викладіть хоча б одну фішку.")
    new = {}
    for p in placements:
        r, c = p["r"], p["c"]
        if not _inside(r, c):
            raise MoveError("Фішка поза полем.")
        if board[r][c] is not None or (r, c) in new:
            raise MoveError("Клітинка вже зайнята.")
        new[(r, c)] = {"l": p["l"], "b": bool(p["b"])}

    rows = {r for r, _ in new}
    cols = {c for _, c in new}
    if len(rows) > 1 and len(cols) > 1:
        raise MoveError("Фішки мають стояти в одному рядку або одному стовпці.")

    def at(r, c):
        if not _inside(r, c):
            return None
        return new.get((r, c)) or board[r][c]

    r0, c0 = next(iter(new))
    if len(new) > 1:
        if len(rows) == 1:
            span = [(r0, c) for c in range(min(cols), max(cols) + 1)]
        else:
            span = [(r, c0) for r in range(min(rows), max(rows) + 1)]
        if any(at(*cell) is None for cell in span):
            raise MoveError("Між фішками не повинно бути порожніх клітинок.")

    first = all(cell is None for row in board for cell in row)
    if first:
        if (CENTER, CENTER) not in new:
            raise MoveError("Перше слово має проходити через центральну клітинку.")
        if len(new) < 2:
            raise MoveError("Перше слово має містити щонайменше дві літери.")
    elif not any(_inside(r + dr, c + dc) and board[r + dr][c + dc] is not None
                 for r, c in new for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))):
        raise MoveError("Нове слово має з'єднуватися з літерами на полі.")

    # ключ (напрям, початок) гарантує, що слово не порахується двічі
    runs = {}
    for r, c in new:
        for dr, dc in ((0, 1), (1, 0)):
            sr, sc = r, c
            while at(sr - dr, sc - dc):
                sr, sc = sr - dr, sc - dc
            cells = []
            rr, cc = sr, sc
            while at(rr, cc):
                cells.append((rr, cc))
                rr, cc = rr + dr, cc + dc
            if len(cells) > 1:
                runs[(dr, sr, sc)] = cells
    if not runs:
        raise MoveError("Хід не утворює жодного слова.")

    words = []
    for key in sorted(runs):
        text, letters, multiplier, parts = "", 0, 1, []
        for cell in runs[key]:
            tile = at(*cell)
            base = 0 if tile["b"] else VALUES[tile["l"]]
            points, bonus = base, None
            if cell in new:  # бонуси діють лише для щойно викладених фішок
                bonus = PREMIUMS.get(cell)
                if bonus == "DL":
                    points *= 2
                elif bonus == "TL":
                    points *= 3
                elif bonus == "DW":
                    multiplier *= 2
                elif bonus == "TW":
                    multiplier *= 3
            text += tile["l"]
            letters += points
            parts.append({"l": tile["l"], "base": base, "points": points,
                          "bonus": bonus, "new": cell in new})
        words.append({"word": text, "letters": letters, "multiplier": multiplier,
                      "score": letters * multiplier, "parts": parts})

    bingo = BINGO_BONUS if len(new) == RACK_SIZE else 0
    return {"words": words, "bingo": bingo,
            "total": sum(w["score"] for w in words) + bingo}


class Game:
    def __init__(self, player_count, dictionary, rng=None):
        self.dictionary = dictionary
        self.rng = rng or random.SystemRandom()
        self.board = [[None] * SIZE for _ in range(SIZE)]
        self.bag = [letter for letter, (n, _) in TILES.items() for _ in range(n)]
        self.rng.shuffle(self.bag)
        self.racks = [[] for _ in range(player_count)]
        self.scores = [0] * player_count
        self.out = [None] * player_count  # None | "resigned" | "time"
        self.current = 0
        self.turn = 1
        self.scoreless = 0
        self.history = []
        self.over = False
        self.result = None
        for i in range(player_count):
            self._refill(i)

    @property
    def scoreless_limit(self):
        # 6 безрезультатних ходів поспіль; для чотирьох гравців — два повні кола
        return max(6, 2 * self.out.count(None))

    def _refill(self, i):
        while self.bag and len(self.racks[i]) < RACK_SIZE:
            self.racks[i].append(self.bag.pop())

    def _require_turn(self, i):
        if self.over:
            raise MoveError("Партію завершено.")
        if i != self.current:
            raise MoveError("Зараз не ваш хід.")

    def _take(self, i, tiles):
        rack = list(self.racks[i])
        for t in tiles:
            if t not in rack:
                raise MoveError("Такої фішки немає на вашій підставці.")
            rack.remove(t)
        return rack

    def _clean(self, placements):
        if not isinstance(placements, list) or len(placements) > RACK_SIZE:
            raise MoveError("Некоректний хід.")
        result = []
        for p in placements:
            try:
                r, c, letter, blank = p["r"], p["c"], p["l"], p.get("b", False)
            except (KeyError, TypeError, AttributeError):
                raise MoveError("Некоректний хід.")
            if (type(r) is not int or type(c) is not int or type(blank) is not bool
                    or not isinstance(letter, str) or letter == BLANK or letter not in TILES):
                raise MoveError("Некоректний хід.")
            result.append({"r": r, "c": c, "l": letter, "b": blank})
        return result

    def preview(self, i, placements):
        """Попередній підрахунок. Словник тут не перевіряється."""
        placements = self._clean(placements)
        self._take(i, [BLANK if p["b"] else p["l"] for p in placements])
        return analyze(self.board, placements)

    def play(self, i, placements):
        self._require_turn(i)
        placements = self._clean(placements)
        rack = self._take(i, [BLANK if p["b"] else p["l"] for p in placements])
        result = analyze(self.board, placements)
        bad = list(dict.fromkeys(w["word"] for w in result["words"]
                                 if w["word"] not in self.dictionary))
        if bad:
            raise MoveError("Немає у словнику: " + ", ".join(w.upper() for w in bad))
        for p in placements:
            self.board[p["r"]][p["c"]] = {"l": p["l"], "b": p["b"]}
        self.racks[i] = rack
        self.scores[i] += result["total"]
        self._refill(i)
        # хід лише з порожніми фішками може дати 0 балів
        self.scoreless = 0 if result["total"] else self.scoreless + 1
        self._log(i, "play", words=result["words"], bingo=result["bingo"],
                  total=result["total"], cells=[[p["r"], p["c"]] for p in placements])
        if not self.racks[i] and not self.bag:
            self._finish("Гравець виклав усі фішки.", finisher=i)
        else:
            self._after_turn()
        return result

    def exchange(self, i, tiles):
        self._require_turn(i)
        if len(self.bag) < RACK_SIZE:
            raise MoveError("Обмін можливий, лише коли в мішечку щонайменше 7 фішок.")
        if (not isinstance(tiles, list) or not 1 <= len(tiles) <= RACK_SIZE
                or not all(isinstance(t, str) for t in tiles)):
            raise MoveError("Виберіть фішки для обміну.")
        self.racks[i] = self._take(i, tiles)
        self._refill(i)  # спершу беремо нові, потім повертаємо старі
        self.bag.extend(tiles)
        self.rng.shuffle(self.bag)
        self.scoreless += 1
        self._log(i, "exchange", count=len(tiles))
        self._after_turn()

    def skip(self, i, reason="pass"):
        self._require_turn(i)
        self.scoreless += 1
        self._log(i, reason)
        self._after_turn()

    def remove_player(self, i, reason):
        """reason: "resigned" або "time" (вичерпано загальний час)."""
        if self.over or self.out[i]:
            return
        self.out[i] = reason
        self._log(i, "resign" if reason == "resigned" else "flag")
        if self.out.count(None) <= 1:
            self._finish("У грі залишився один гравець.")
        elif i == self.current:
            self._advance()

    def _log(self, i, kind, **extra):
        self.history.append({"turn": self.turn, "player": i, "type": kind, **extra})

    def _after_turn(self):
        if self.scoreless >= self.scoreless_limit:
            self._finish(f"{self.scoreless} ходів поспіль без балів.")
        else:
            self._advance()

    def _advance(self):
        n = len(self.racks)
        for step in range(1, n + 1):
            j = (self.current + step) % n
            if not self.out[j]:
                self.current = j
                break
        self.turn += 1

    def _finish(self, reason, finisher=None):
        before = list(self.scores)
        adjustments = [0] * len(self.scores)
        leftovers = [sum(VALUES[t] for t in rack) for rack in self.racks]
        for i, value in enumerate(leftovers):
            adjustments[i] -= value
        if finisher is not None:
            adjustments[finisher] += sum(leftovers)
        self.scores = [s + a for s, a in zip(self.scores, adjustments)]
        eligible = [i for i in range(len(self.scores)) if not self.out[i]] \
            or list(range(len(self.scores)))
        # за рівності вирішують бали до фінальних поправок
        best = max((self.scores[i], before[i]) for i in eligible)
        self.over = True
        self.turn += 1
        self.result = {
            "reason": reason, "adjustments": adjustments,
            "winners": [i for i in eligible if (self.scores[i], before[i]) == best],
        }
