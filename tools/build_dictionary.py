"""Build extension data: host/dictionary.db. Only needed to refresh the dictionary.

Sources (downloaded into tools/.cache):
  meanings  Wiktionary German-English, via github.com/Vuizur/Wiktionary-Dictionaries (CC BY-SA)
  genders   German Wiktionary nouns, via github.com/gambolputty/german-nouns (CC BY-SA)
  levels    Goethe A1/A2/B1 word lists, via github.com/ilkermeliksitki/goethe-institute-wordlist
"""

import csv
import html
import io
import json
import re
import sqlite3
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "tools" / ".cache"
OUT = ROOT / "host" / "dictionary.db"

REPOS = {
    "Vuizur/Wiktionary-Dictionaries": "German-English Wiktionary dictionary.tsv",
    "gambolputty/german-nouns": "german_nouns/nouns.csv",
    "ilkermeliksitki/goethe-institute-wordlist": "",
}

# A form listed under this many headwords is an article or auxiliary that
# leaked out of a conjugation table ("einen", "wird"), not a real form.
MAX_HEADWORDS_PER_FORM = 6

# Word groups the Goethe lists print as tables, so they are missing from the files.
A1_EXTRA = """
Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag Januar Februar März
April Mai Juni Juli August September Oktober November Dezember Frühling Sommer
Herbst Winter null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf
zwanzig dreißig hundert tausend rot blau grün gelb schwarz weiß grau braun
ich du er sie es wir ihr der die das ein eine kein mein dein sein haben
werden und oder nicht ja nein
""".split()


def fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    paths = {}
    for repo, wanted in REPOS.items():
        target = CACHE / repo.split("/")[1]
        if not target.exists():
            url = f"https://github.com/{repo}"
            subprocess.run(
                ["git", "clone", "-q", "--depth", "1", "--filter=blob:none",
                 "--no-checkout", url, str(target)], check=True)
            checkout = ["git", "-C", str(target), "checkout", "-q", "HEAD"]
            subprocess.run(checkout + (["--", wanted] if wanted else []), check=True)
        paths[repo] = target / wanted if wanted else target
    return list(paths.values())


SECTION = re.compile(r"<i>(.*?)</i><br>\s*<ol>(.*?)</ol>", re.S)
ITEM = re.compile(r"<li>(.*?)</li>", re.S)


def clean(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text))).strip()


def read_meanings(path):
    senses, forms, spread = [], [], Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        names, _, body = line.partition("\t")
        names = names.split("|")
        head = names[0].strip()
        found = False
        for pos, items in SECTION.findall(body):
            glosses = [g for g in map(clean, ITEM.findall(items)) if g]
            if glosses:
                senses.append((head, pos, json.dumps(glosses, ensure_ascii=False)))
                found = True
        if found and " " not in head:
            for form in {n.strip() for n in names[1:]}:
                if form and " " not in form and form != head:
                    forms.append((form, head))
                    spread[form] += 1
    return senses, [f for f in forms if spread[f[0]] <= MAX_HEADWORDS_PER_FORM]


def read_nouns(path):
    genders, forms = defaultdict(list), set()
    for row in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))):
        lemma = row["lemma"]
        if "Substantiv" not in row["pos"] or not lemma[:1].isupper():
            continue
        if "Nachname" in row["pos"] or "Vorname" in row["pos"]:
            continue
        found = [row[k] for k in ("genus", "genus 1", "genus 2", "genus 3", "genus 4")]
        has_singular = any(v for k, v in row.items() if k.startswith("nominativ singular"))
        if not any(found) and not has_singular and "Toponym" not in row["pos"]:
            found = ["p"]  # plural only: die Leute, die Eltern
        for g in found:
            if g in ("m", "f", "n", "p") and g not in genders[lemma]:
                genders[lemma].append(g)
        for key, value in row.items():
            if value and key.split(" ")[0] in ("nominativ", "genitiv", "dativ", "akkusativ"):
                if value != lemma and " " not in value:
                    forms.add((value, lemma))
    return [(w, "".join(g)) for w, g in genders.items() if g], forms


def read_levels(root):
    levels = {w: "A1" for w in A1_EXTRA}
    for level in ("a1", "a2", "b1"):
        for path in sorted((root / level).glob("*.tsv")):
            for line in path.read_text(encoding="utf-8").splitlines():
                entry = line.split("\t")[0]
                entry = re.sub(r"\([^)]*\)", "", entry).split(",")[0].strip()
                for part in entry.split("/"):
                    word = re.sub(r"^(der|die|das|sich)\s+", "", part.strip()).strip(" -!.?")
                    if word and " " not in word:
                        levels.setdefault(word, level.upper())
    return levels


def main():
    meanings, nouns, goethe = fetch()
    senses, verb_forms = read_meanings(meanings)
    genders, noun_forms = read_nouns(nouns)
    levels = read_levels(goethe)

    OUT.unlink(missing_ok=True)
    db = sqlite3.connect(OUT)
    db.executescript("""
        CREATE TABLE senses (word TEXT, pos TEXT, glosses TEXT);
        CREATE TABLE forms  (form TEXT, word TEXT, PRIMARY KEY (form, word)) WITHOUT ROWID;
        CREATE TABLE nouns  (word TEXT PRIMARY KEY, genders TEXT) WITHOUT ROWID;
        CREATE TABLE levels (word TEXT PRIMARY KEY, level TEXT) WITHOUT ROWID;
    """)
    db.executemany("INSERT INTO senses VALUES (?,?,?)", senses)
    db.executemany("INSERT OR IGNORE INTO forms VALUES (?,?)", verb_forms)
    db.executemany("INSERT OR IGNORE INTO forms VALUES (?,?)", noun_forms)
    db.executemany("INSERT INTO nouns VALUES (?,?)", genders)
    db.executemany("INSERT INTO levels VALUES (?,?)", levels.items())
    db.execute("CREATE INDEX senses_word ON senses(word)")
    db.commit()
    db.execute("VACUUM")
    for table in ("senses", "forms", "nouns", "levels"):
        print(table, db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
    print(f"{OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
