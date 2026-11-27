#!/usr/bin/env python3
"""Збирає ігровий словник з офіційного релізу ВЕСУМ (https://github.com/brown-uk/dict_uk).

    python build_dictionary.py                     # нічого не робить, якщо словник уже є
    python build_dictionary.py --force             # перебудувати
    python build_dictionary.py --force --version 6.8.6
    python build_dictionary.py --force --source dict_corp_vis.txt.bz2

words_spell.txt не зберігається в репозиторії й не викладається окремим файлом
релізу: його створює `./gradlew expand`. Тому беремо файл релізу
dict_corp_vis.txt.bz2 (усі словоформи з тегами) і застосовуємо той самий фільтр,
яким ВЕСУМ формує words_spell.txt (Util.groovy, print_word_list).
Далі лишаємо тільки слова, які можна викласти фішками.
"""
import argparse
import bz2
import gzip
import json
import re
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

DEFAULT_VERSION = "6.8.6"
URL = "https://github.com/brown-uk/dict_uk/releases/download/v{v}/dict_corp_vis.txt.bz2"
OUT_DIR = Path(__file__).resolve().parent / "dictionary"
WORDS = OUT_DIR / "words.txt.gz"
META = OUT_DIR / "meta.json"

# фільтр words_spell.txt з Util.groovy
NOT_SPELL = re.compile(r":(bad|subst|alt|short|long|slang|arch|vulg|obsc)")
SHORT_OK = re.compile(r"insert:short|adj:m:v_(naz|zna).*:short")
SUPERLATIVE = re.compile(r"^((що(як)?|як)?най)?(більш|менш|скоріш|перш)$")
# правила гри: без власних назв та абревіатур
NOT_GAME = re.compile(r":(prop|abbr)(:|$)")
# лише малі українські літери; апостроф тільки всередині слова
PLAYABLE = re.compile(r"^[а-щьюяєіїґ]+(?:'[а-щьюяєіїґ]+)*$")


def is_spelling_form(word, tag):
    if word.endswith("."):
        return False
    return bool(not NOT_SPELL.search(tag) or SHORT_OK.search(tag) or SUPERLATIVE.search(word))


def extract_words(lines):
    words = set()
    for line in lines:
        parts = line.split("#", 1)[0].split()
        if len(parts) < 2:
            continue
        word, tag = parts[0], parts[1]
        word = word.replace("’", "'").replace("ʼ", "'")
        if (2 <= len(word) <= 15 and PLAYABLE.match(word)
                and is_spelling_form(word, tag) and not NOT_GAME.search(tag)):
            words.add(word)
    return words


def build(source, version):
    with bz2.open(source, "rt", encoding="utf-8") as f:
        words = extract_words(f)
    if len(words) < 1_000_000:
        sys.exit(f"Помилка: лише {len(words)} слів — формат джерела змінився?")
    # порядок за байтами cp1251 потрібен для двійкового пошуку на сервері
    blob = b"\n".join(sorted(w.encode("cp1251") for w in words)) + b"\n"
    OUT_DIR.mkdir(exist_ok=True)
    tmp = WORDS.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(blob, 9, mtime=0))
    tmp.replace(WORDS)
    META.write_text(json.dumps({
        "name": "ВЕСУМ", "version": version, "words": len(words),
        "built": date.today().isoformat(),
        "source": "https://github.com/brown-uk/dict_uk",
        "license": "CC BY-NC-SA 4.0",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Готово: {len(words)} словоформ, {WORDS.stat().st_size / 1e6:.1f} МБ")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--version", default=DEFAULT_VERSION)
    p.add_argument("--source", help="локальний dict_corp_vis.txt.bz2")
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    if WORDS.exists() and not a.force:
        print("Словник уже зібрано (--force, щоб перебудувати).")
        return
    if a.source:
        build(a.source, a.version)
        return
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "dict.bz2"
        url = URL.format(v=a.version)
        print("Завантаження", url)
        urllib.request.urlretrieve(url, path)
        build(path, a.version)


if __name__ == "__main__":
    main()
