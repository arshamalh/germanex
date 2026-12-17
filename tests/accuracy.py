"""Measure how often the underlines are right, against a hand-annotated corpus.

Get a test file first:
  curl -LO https://raw.githubusercontent.com/UniversalDependencies/UD_German-GSD/master/de_gsd-ud-test.conllu
  .venv/bin/python tests/accuracy.py de_gsd-ud-test.conllu
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "host"))
from grammar import Analyzer


def read_conllu(path):
    text, tokens = "", []
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("# text = "):
            text = line[9:]
        elif not line and tokens:
            yield text, tokens
            tokens = []
        elif line and line[0] != "#":
            tokens.append(line.split("\t"))


def main(path):
    sentences = list(read_conllu(path))
    results = Analyzer().analyze([text for text, _ in sentences])
    counts = Counter()
    for (text, tokens), predicted in zip(sentences, results):
        got = {(t[0], t[1]): t[4] for t in predicted}
        pos = 0
        for cols in tokens:
            if "-" in cols[0] or "." in cols[0]:
                continue
            start = text.find(cols[1], pos)
            if start < 0:
                continue
            pos = end = start + len(cols[1])
            if cols[3] in ("NOUN", "PROPN"):
                feats = dict(f.split("=") for f in cols[5].split("|") if "=" in f)
                counts[feats.get("Case"), got.get((start, end))] += 1
    for case in ("Acc", "Dat"):
        hit = counts[case, case]
        shown = sum(n for (gold, p), n in counts.items() if p == case)
        real = sum(n for (gold, _), n in counts.items() if gold == case)
        print(f"{case}: {hit / shown:.1%} of underlines right, "
              f"{hit / real:.1%} of {real} such nouns found")


if __name__ == "__main__":
    main(sys.argv[1])
