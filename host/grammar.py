"""German grammar analysis: which word is what, and which case each noun is in.

spaCy does the heavy lifting. On top of it sit a few rules that German grammar
makes certain ("mit" always takes the dative), which fix typical model slips.
"""

import re

MODEL = "de_core_news_md"

ACC_PREPS = {"für", "fürs", "durch", "durchs", "gegen", "ohne", "um", "ums"}
DAT_PREPS = {
    "mit", "bei", "beim", "von", "vom", "zu", "zum", "zur", "aus", "nach",
    "seit", "gegenüber", "samt", "im", "am",
}
# Two-way prepositions fused with an accusative article.
ACC_FUSED = {"ins", "ans", "aufs"}

# Articles and article-like words whose ending settles the case by itself.
DET_STEMS = (
    "d|ein|kein|mein|dein|sein|ihr|unser|euer|eur|dies|jed|jen|welch|manch|solch"
)
EM_DET = re.compile(rf"^(?:{DET_STEMS})em$", re.I)   # dem, einem, meinem -> Dat
ONLY_ACC_DET = re.compile(r"^(?:ein|jed)en$", re.I)  # no plural, so never dative
EN_DET = re.compile(rf"^(?:{DET_STEMS})en$", re.I)   # den, einen -> Acc sg / Dat pl

NOUN_TAGS = {"NOUN", "PROPN"}
WORD = re.compile(r"[^\W\d_]")


def _feat(token, name):
    value = token.morph.get(name)
    return value[0] if value else None


def _determiner(noun):
    for child in noun.lefts:
        if child.pos_ == "DET":
            return child
    return None


def _preposition(noun):
    """The preposition directly governing this noun, if there is one."""
    head = noun.head
    if head.i < noun.i and head.pos_ == "ADP" and noun.dep_ == "nk":
        return head
    return None


def noun_case(noun):
    """Return (case, reason) for a noun. Either may be None."""
    case = _feat(noun, "Case")
    det = _determiner(noun)
    det_text = det.text.lower() if det is not None else ""
    prep = _preposition(noun)

    if prep is not None:
        name = prep.text.lower()
        reason = f"after “{name}”"
        if name in ACC_PREPS or name in ACC_FUSED:
            return "Acc", reason
        if name in DAT_PREPS:
            return "Dat", reason
        if EM_DET.match(det_text):
            return "Dat", reason
        if ONLY_ACC_DET.match(det_text):
            return "Acc", reason
        return case, reason if case in ("Acc", "Dat") else None

    if EM_DET.match(det_text):
        case = "Dat"
    elif ONLY_ACC_DET.match(det_text):
        case = "Acc"
    elif noun.dep_ == "pd" and noun.head.lemma_ in ("sein", "werden", "bleiben"):
        case = "Nom"  # "Das ist mein Ding": both sides of "sein" are nominative
    elif EN_DET.match(det_text) and case in ("Nom", "Gen", None):
        # "den" is never nominative or genitive.
        case = "Dat" if _feat(noun, "Number") == "Plur" else "Acc"
    elif noun.dep_ == "oa" and case in ("Nom", None) and det_text != "der":
        case = "Acc"

    reason = None
    verb = noun.head
    if verb.pos_ in ("VERB", "AUX"):
        if noun.dep_ == "oa" and case == "Acc":
            reason = f"direct object of “{verb_lemma(verb)}”"
        elif noun.dep_ == "da" and case == "Dat":
            reason = f"indirect object of “{verb_lemma(verb)}”"
    return case, reason


def verb_lemma(token):
    """Dictionary form of a verb, with a split-off prefix put back on:
    "Sie steht um sieben auf" -> aufstehen."""
    lemma = token.lemma_
    for child in token.children:
        if child.dep_ == "svp" and child.pos_ in ("ADP", "ADV", "ADJ"):
            prefix = child.text.lower()
            if not lemma.startswith(prefix):
                return prefix + lemma
    return lemma


def lemma_of(token):
    if token.pos_ in ("VERB", "AUX"):
        return verb_lemma(token)
    if token.dep_ == "svp" and token.head.pos_ in ("VERB", "AUX"):
        # Hovering the "auf" of "steht ... auf" should explain aufstehen.
        return verb_lemma(token.head)
    return token.lemma_


class Analyzer:
    def __init__(self):
        import spacy

        self.nlp = spacy.load(MODEL, exclude=["ner"])

    def analyze(self, texts):
        """One list of tokens per text:
        [start, end, lemma, pos, case, gender, number, reason]
        Offsets count UTF-16 units, the way JavaScript counts."""
        return [
            self._tokens(text, doc)
            for text, doc in zip(texts, self.nlp.pipe(texts, batch_size=32))
        ]

    def _tokens(self, text, doc):
        to_js = _utf16_offsets(text)
        out = []
        for t in doc:
            if not WORD.search(t.text):
                continue
            pos = t.pos_
            if t.dep_ == "svp" and t.head.pos_ in ("VERB", "AUX"):
                pos = "VERB"
            case = reason = None
            if pos in NOUN_TAGS:
                case, reason = noun_case(t)
            out.append([
                to_js(t.idx), to_js(t.idx + len(t.text)), lemma_of(t), pos,
                case, _feat(t, "Gender"), _feat(t, "Number"), reason,
            ])
        return out


def _utf16_offsets(text):
    if text.isascii() or max(text) < "\U00010000":
        return lambda i: i
    table, n = [], 0
    for ch in text:
        table.append(n)
        n += 2 if ch >= "\U00010000" else 1
    table.append(n)
    return table.__getitem__
