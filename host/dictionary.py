"""Offline German-English lookups. Every answer takes about a millisecond."""

import json
import re
import sqlite3

ARTICLES = {"m": "der", "f": "die", "n": "das", "p": "die"}
GENDERS = {"Masc": "m", "Fem": "f", "Neut": "n"}

# spaCy's part of speech -> the section names Wiktionary uses, best first.
SECTIONS = {
    "NOUN": ("noun", "name"),
    "PROPN": ("name", "noun", "abbrev"),
    "VERB": ("verb",),
    "AUX": ("verb",),
    "ADJ": ("adj", "adv"),
    "ADV": ("adv", "adj", "particle"),
    "ADP": ("prep", "postp", "adv"),
    "DET": ("article", "det", "pron", "adj"),
    "PRON": ("pron", "det", "article"),
    "CCONJ": ("conj",),
    "SCONJ": ("conj",),
    "PART": ("particle", "adv"),
    "NUM": ("num",),
    "INTJ": ("intj", "particle"),
}
LABELS = {
    "NOUN": "noun", "PROPN": "name", "VERB": "verb", "AUX": "verb",
    "ADJ": "adjective", "ADV": "adverb", "ADP": "preposition", "DET": "article",
    "PRON": "pronoun", "CCONJ": "conjunction", "SCONJ": "conjunction",
    "PART": "particle", "NUM": "number", "INTJ": "interjection",
}

# Small words whose changed forms the dictionary explains badly or not at all.
SMALL_WORDS = {
    "der": "the (masculine); who, that", "die": "the (feminine or plural); who, that",
    "das": "the (neuter); that, which",
    "den": "the (accusative masculine, or dative plural)",
    "dem": "the (dative masculine or neuter)", "des": "the (genitive); of the",
    "denen": "whom, which, them (dative plural)", "dessen": "whose, of which",
    "deren": "whose, of which, their",
    "ein": "a, an", "eine": "a, an (feminine)",
    "einen": "a, an (accusative masculine)", "einem": "a, an (dative masculine or neuter)",
    "einer": "a, an (dative or genitive feminine); one of", "eines": "of a; one of",
    "ich": "I", "mich": "me (accusative)", "mir": "me, to me (dative)",
    "du": "you", "dich": "you (accusative)", "dir": "you, to you (dative)",
    "er": "he, it", "ihn": "him, it (accusative)", "ihm": "him, it (dative)",
    "es": "it", "wir": "we", "uns": "us, ourselves", "euch": "you (plural, object)",
    "sie": "she, her; they, them",
    "ihnen": "them, to them (dative)", "Ihnen": "you, to you (formal, dative)",
    "ihr": "her; their; you (plural); to her (dative)",
    "Ihr": "your (formal); her, their; you (plural)",
    "sich": "oneself, himself, herself, themselves",
    "im": "in the (in + dem)", "am": "at the, on the (an + dem)", "ins": "into the (in + das)",
    "ans": "to the (an + das)", "zum": "to the (zu + dem)", "zur": "to the (zu + der)",
    "vom": "from the (von + dem)", "beim": "at the, while (bei + dem)",
    "fürs": "for the (für + das)", "aufs": "onto the (auf + das)",
    "ums": "around the (um + das)", "durchs": "through the (durch + das)",
}
POSSESSIVE = re.compile(r"^(mein|dein|sein|ihr|unser|euer|eur|kein)(e|en|em|er|es)$", re.I)
POSSESSIVE_MEANING = {
    "mein": "my", "dein": "your", "sein": "his, its", "ihr": "her, their",
    "unser": "our", "euer": "your (plural)", "eur": "your (plural)", "kein": "no, not a",
}
FORMAL_IHR = "your (formal); her, their"

# Meanings marked like this are left out when there are better ones.
WEAK = re.compile(r"\b(obsolete|archaic|dated|regional|rare|poetic)\b", re.I)
DESCRIPTION = re.compile(r"(expresses|indicates|denotes|forms|used|introduces|a municipality)\b", re.I)
REMARK = re.compile(r"(grammatically|especially|usually|often|short for|such as|with like)\b", re.I)
LATIN_NAME = re.compile(r"^[A-Z][a-z]+ [a-z]+ [a-z]+$|^[A-Z][a-z]+ [a-z]+(?:us|um|is|ens)$")
COMPOUND_KINDS = {"NOUN": "noun", "ADJ": "adj", "VERB": "verb", None: "noun"}
LINKERS = ("", "s", "es", "n", "en", "er", "e")


class Dictionary:
    def __init__(self, path):
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)

    def _one(self, sql, *args):
        row = self.db.execute(sql, args).fetchone()
        return row[0] if row else None

    def _senses(self, word):
        rows = self.db.execute("SELECT pos, glosses FROM senses WHERE word = ?", (word,))
        return [(pos, json.loads(glosses)) for pos, glosses in rows]

    def _genders(self, word):
        return self._one("SELECT genders FROM nouns WHERE word = ?", word) or ""

    def lookup(self, word, lemma=None, pos=None, gender=None, number=None):
        """Everything the popup shows about a word, except Claude's part."""
        small = self._small_word(word, pos, number)
        if small:
            return small

        head = glosses = None
        for candidate in self._candidates(word, lemma, pos):
            glosses = self._glosses(candidate, pos)
            if glosses:
                head = candidate
                break

        parts = None
        if head is None:
            head = self._known_noun(word, lemma) if pos in ("NOUN", "PROPN", None) else None
            head = head or lemma or word
            if head.isupper() and len(head) > 4:
                head = head.capitalize() if pos in ("NOUN", "PROPN") else head.lower()
            if pos in COMPOUND_KINDS:
                parts = self._split_compound(head, COMPOUND_KINDS[pos])
            if not parts and not self._genders(head):
                # An unknown word: its guessed base form may be wrong, so show it
                # as it stands on the page.
                head = word
                gender = None if number == "Plur" else gender

        is_noun = pos == "NOUN" or (pos is None and bool(self._genders(head)))
        return {
            "head": head,
            "article": self._article(head, gender, parts) if is_noun else None,
            "level": self._level(head),
            "pos": LABELS.get(pos),
            "meanings": glosses or [],
            "parts": parts,
        }

    def _small_word(self, word, pos, number):
        if pos in ("NOUN", "PROPN", "VERB", "AUX"):
            return None
        if word == "Sie":  # also starts sentences, where it can mean she or they
            meaning = "she, it" if number == "Sing" else "you (formal); they"
            return {"head": word, "article": None, "level": "A1", "pos": LABELS.get(pos),
                    "meanings": [meaning], "parts": None}
        meaning = SMALL_WORDS.get(word) or SMALL_WORDS.get(word.lower())
        if not meaning:
            match = POSSESSIVE.match(word)
            if not match:
                return None
            stem = match.group(1)
            meaning = FORMAL_IHR if stem == "Ihr" else POSSESSIVE_MEANING[stem.lower()]
        keep = word in SMALL_WORDS or word.startswith("Ihr")
        return {"head": word if keep else word.lower(), "article": None,
                "level": "A1", "pos": LABELS.get(pos), "meanings": [meaning], "parts": None}

    def _candidates(self, word, lemma, pos):
        """Spellings to try, most trustworthy first."""
        seen = set()
        bases = [w for w in (lemma, word) if w]
        noun = pos in ("NOUN", "PROPN")

        def fresh(item):
            if item and item not in seen:
                seen.add(item)
                return True
            return False

        for base in bases:
            cased = base[:1].upper() + base[1:].lower() if base.isupper() else base
            cap, low = cased[:1].upper() + cased[1:], cased[:1].lower() + cased[1:]
            for item in (base, cased, *((cap, low) if noun else (low, cap))):
                if fresh(item):
                    yield item
        for base in (word, word.lower(), word.capitalize()):
            rows = self.db.execute("SELECT word FROM forms WHERE form = ?", (base,)).fetchall()
            # Nouns are the capitalised headwords; keep the kind that fits.
            rows.sort(key=lambda r: (r[0][:1].isupper() != noun, len(r[0])))
            for (item,) in rows:
                if fresh(item):
                    yield item
        for base in bases:
            # Old and Swiss spellings: Kompromiß / Kompromiss, Fuss / Fuß.
            for variant in (base.replace("ss", "ß"), base.replace("ß", "ss")):
                if fresh(variant):
                    yield variant
            # -ing words: "dampfend" -> dampfen.
            if base.endswith("end") and len(base) > 5 and fresh(base[:-1]):
                yield base[:-1]

    def _glosses(self, word, pos):
        senses = self._senses(word)
        if not senses:
            return None
        wanted = SECTIONS.get(pos, ())
        rank = {name: i for i, name in enumerate(wanted)}
        # The right kind of word first; the rest only if nothing fits.
        fitting = [s for s in senses if s[0] in rank]
        fitting.sort(key=lambda s: rank[s[0]])
        chosen = fitting or senses
        raw = [g for _, glosses in chosen[:2] for g in glosses]
        return _shorten([g for g in raw if not _is_weak(g)] or raw)

    def _known_noun(self, word, lemma):
        for item in (lemma, word):
            if item and self._genders(item):
                return item
        row = self._one(
            "SELECT f.word FROM forms f JOIN nouns n ON n.word = f.word WHERE f.form = ?", word)
        return row

    def _article(self, head, gender, parts):
        genders = self._genders(head)
        if not genders and parts:
            genders = self._genders(parts[-1]["word"])
        wanted = GENDERS.get(gender)
        if wanted and (wanted in genders or not genders):
            return ARTICLES[wanted]
        return ARTICLES[genders[0]] if genders else None

    def _level(self, head):
        return self._one("SELECT level FROM levels WHERE word = ?", head)

    def _split_compound(self, word, kind):
        """"Ausbildungsdauer" -> Ausbildung + Dauer. The longest last part wins,
        since it carries the basic meaning and the gender."""
        if len(word) < 7 or not word.replace("-", "").isalpha():
            return None
        for cut in range(3, len(word) - 2):
            tail = self._part(word[cut:], (kind,))
            if not tail:
                continue
            front = word[:cut].rstrip("-")
            for linker in LINKERS:
                if not front.endswith(linker):
                    continue
                stem = front[: len(front) - len(linker)]
                if len(stem) < 3:
                    continue
                part = self._part(stem, ("noun", "adj", "verb", "prep", "adv"))
                if part:
                    return [part, tail]
                inner = self._split_compound(stem, "noun")
                if inner:
                    return inner + [tail]
        return None

    def _part(self, text, kinds):
        low, cap = text.lower(), text.capitalize()
        for item in (cap, cap + "e", low, low + "en"):
            for pos, glosses in self._senses(item):
                if pos in kinds and (item == cap or item == low or len(kinds) > 1):
                    return {"word": item, "meaning": ", ".join(_shorten(glosses)[:2])}
        return None


def _is_weak(gloss):
    return gloss.startswith("(") and bool(WEAK.search(gloss.split(")")[0]))


def _shorten(glosses):
    """Long dictionary definitions -> short meanings: ["bag", "pocket"]."""
    out = []

    def add(piece):
        piece = re.sub(r"\s+([,.])", r"\1", re.sub(r"\s+", " ", piece)).strip(" ,.")
        piece = re.sub(r"^(?:a|an|the) (?=\S+$)", "", piece)
        if piece and piece not in out:
            out.append(piece)

    for gloss in glosses:
        bare = re.sub(r"\[[^\]]*\]", "", gloss)
        while re.search(r"\([^()]*\)", bare):
            bare = re.sub(r"\([^()]*\)", "", bare)
        # Explanations that are nothing but a bracket stay as they are.
        for piece in (bare if bare.strip(" ,;.") else gloss).split(";"):
            for part in [piece] if DESCRIPTION.match(piece.strip()) else piece.split(","):
                add(part)

    useful = [p for p in out if not LATIN_NAME.match(p) and "obsolete" not in p
              and not REMARK.match(p)] or out
    # "house cat, female house cat, cat" -> "cat"
    singles = {p for p in useful if " " not in p}
    result = []
    for piece in useful:
        last = piece.split(" ")[-1]
        if last in singles and not piece.startswith("to "):
            piece = last
        if piece not in result:
            result.append(piece)
    # "indicates a proposal ..." describes the word; real translations go first.
    result.sort(key=lambda p: bool(DESCRIPTION.match(p)))
    return result
