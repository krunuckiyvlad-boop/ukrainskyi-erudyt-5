"""Швидка перевірка слів. Увесь словник — один відсортований блок байтів (cp1251),
пошук двійковий: кілька десятків МБ пам'яті замість сотень для set()."""
import gzip
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent / "dictionary"


class Dictionary:
    def __init__(self, path=BASE / "words.txt.gz"):
        path = Path(path)
        if not path.exists():
            raise RuntimeError("Немає словника. Запустіть: python build_dictionary.py")
        self._blob = gzip.decompress(path.read_bytes())
        meta = path.parent / "meta.json"
        self.meta = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}

    def __contains__(self, word):
        try:
            target = word.lower().encode("cp1251")
        except UnicodeEncodeError:
            return False
        if not target or b"\n" in target:
            return False
        blob, lo, hi = self._blob, 0, len(self._blob)
        while lo < hi:  # lo та hi завжди на початку рядка
            start = blob.rfind(b"\n", 0, (lo + hi) // 2) + 1
            end = blob.index(b"\n", start)
            line = blob[start:end]
            if line == target:
                return True
            if line < target:
                lo = end + 1
            else:
                hi = start
        return False
