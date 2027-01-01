"""Clue writing.

Every clue is a compressed, answer-masked version of the news sentence the
answer came from.  How much of that sentence survives is the creator's main
difficulty lever (`clue_style`):

  terse     four to seven informative words, drawn from the article body
  standard  the headline with the answer taken out
  generous  the headline with the answer taken out plus one clause of context

The clue never contains its own answer (check_puzzle.py rejects that), and it
never contains a different word of the answer either.
"""
from __future__ import annotations

import re

TOPIC_LABEL = {
    "sports": "Sport",
    "entertainment": "Entertainment",
    "current_affairs": "Current affairs",
    "other": "World",
}

FILLER = set(
    """the a an of in on at to for from with by as and or but after before over under
    into out up down is are was were be been being has have had will would can could
    this that these those its their his her our your my it he she they we you i
    says said say report reports reported new latest live watch video photos""".split()
)


def _mask(text: str, answer: str) -> str:
    stem = answer[:-1] if answer.endswith("S") and len(answer) > 4 else answer
    pat = r"\b" + re.escape(stem) + r"(?:'?S|ES)?\b"
    return re.sub(pat, " ", text, flags=re.I)


def _tidy(text: str, outlet: str = "") -> str:
    if outlet:
        text = re.sub(r"\s*[-|]\s*" + re.escape(outlet) + r"\s*$", "", text, flags=re.I)
    text = re.sub(r"^\s*(?:watch|live|video|exclusive|breaking|opinion|analysis)\s*[:\-]\s*", "", text, flags=re.I)
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)
    text = text.strip(" ,;:-.\"'")
    text = re.sub(r"^[,;:\-]\s*", "", text)
    return text.strip()


def _window(text: str, answer: str, n: int) -> str:
    """The n words around the answer, so the clue keeps the answer's context."""
    words = text.split()
    pos = None
    for i, w in enumerate(words):
        if answer.lower() in re.sub(r"[^a-z]", "", w.lower()):
            pos = i
            break
    if pos is None:
        return _trim_words(text, n)
    start = max(0, min(pos - n // 2, len(words) - n))
    return " ".join(words[start:start + n])


def _trim_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    cut = " ".join(words[:max_words])
    return cut.rstrip(" ,;:-")


def _informative(text: str, n: int) -> str:
    """Keep the n most informative words, in their original order."""
    words = text.split()
    if len(words) <= n:
        return text
    keep = sorted(
        range(len(words)),
        key=lambda i: (words[i].lower() in FILLER, -len(words[i])),
    )[:n]
    return " ".join(words[i] for i in sorted(keep))


BAD_SOURCE = re.compile(
    r"(press release|media advisory|subscribe|sign up|newsletter|cookie|advertisement|"
    r"all rights reserved|read more|click here|follow us|\u00b7|\|)", re.I
)

ORPHAN_ARTICLE = re.compile(r"\b(?:a|an)\s+(?=[bcdfghjklmnpqrstvwxyzBCDFGHJKLMNPQRSTVWXYZ])")
DANGLING_END = re.compile(r"\b(?:a|an|the|of|for|to|in|on|at|by|with|from|and|or|as|is|was|are|were)\s*$", re.I)


def _clean_gap(text: str) -> str:
    """Tidy what masking the answer out left behind."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+'", "'", text)          # "Rukh 's" -> "Rukh's"
    text = re.sub(r"'+", "'", text)
    text = re.sub(r"^[A-Za-z]{1,2}\s+(?=[A-Z0-9])", "", text)  # "S 2027" -> "2027"
    text = re.sub(r"\b(\w)'s\s+\1\b", r"\1", text)
    text = ORPHAN_ARTICLE.sub("", text)
    text = re.sub(r"\b(?:an|a)\s+(?=[aeiouAEIOU])", "an ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\b(\w+)\s+\1\b", r"\1", text)  # "the the"
    return text.strip(" ,;:-")


def clue_quality(clue: str) -> float:
    """Prefer clues that read like a sentence fragment and give enough to bite on."""
    score = 0.0
    words = clue.split()
    score += min(len(words), 14) / 14.0
    if DANGLING_END.search(clue):
        score -= 0.6
    if re.search(r"\b(?:a|an)\s+[bcdfghjklmnpqrstvwxyz]", clue, re.I):
        score -= 0.3
    if clue.count(",") > 2:
        score -= 0.2
    if len(clue) < 25:
        score -= 0.4
    if re.match(r"^(?:and|but|or|as|which|who|that)\b", clue, re.I):
        score -= 0.3
    if re.search(r"'\s", clue) or re.search(r"\s'", clue):
        score -= 0.5
    if re.search(r"\b(?:unable to|about to|going to)\s", clue, re.I):
        score -= 0.4
    if clue.count('"') + clue.count("'") > 2:
        score -= 0.5
    if re.match(r"^(?:we|our|you|your|it)\b", clue, re.I):
        score -= 0.3
    if re.search(r"\d{4}|\d+\s*(?:am|pm|ist)", clue, re.I):
        score -= 0.2
    return score


def _edge_score(sentence: str, answer: str) -> float:
    """Masking a word at the edge of a sentence leaves a complete phrase."""
    words = sentence.split()
    if not words:
        return 0.0
    low = answer.lower()
    for i, w in enumerate(words):
        if low in re.sub(r"[^a-z]", "", w.lower()):
            if i <= 1 or i >= len(words) - 2:
                return 0.6
            if i <= 3 or i >= len(words) - 4:
                return 0.25
            return 0.0
    return 0.0


def _valid(clue: str, answer: str) -> bool:
    flat = re.sub(r"[^a-z]", "", clue.lower())
    if answer.lower() in flat:
        return False
    return 15 <= len(clue) <= 110 and len(clue.split()) >= 3


def make_clue(c: dict, policy: dict) -> str:
    """A clue built only from a sentence that actually contains the answer."""
    answer = c["answer"]
    style = policy["clue_style"]
    outlet = c.get("outlet", "")
    title = c["title"]
    title_has = answer.lower() in title.lower()
    body_sents = [s for s in c.get("body_sentences", []) if answer.lower() in s.lower()][:3]

    tries: list[str] = []
    tries_with_source: list[tuple[str, str]] = []
    if style == "terse":
        # hardest: a short fragment of the article, not the headline
        for sent in body_sents[:2]:
            tries.append(_trim_words(_mask(_window(sent, answer, 11), answer), 11))
            tries_with_source.append((tries[-1], sent))
        if title_has:
            tries.append(_trim_words(_mask(_window(title, answer, 8), answer), 8))
            tries_with_source.append((tries[-1], title))
    elif style == "generous":
        # keep the whole headline so the story is easy to place
        if title_has:
            tries.append(_mask(title, answer))
            tries_with_source.append((tries[-1], title))
        for sent in body_sents[:2]:
            tries.append(_trim_words(_mask(sent, answer), 22))
            tries_with_source.append((tries[-1], sent))
    else:  # standard
        if title_has:
            tries.append(_trim_words(_mask(title, answer), 16))
            tries_with_source.append((tries[-1], title))
        for sent in body_sents[:2]:
            tries.append(_trim_words(_mask(sent, answer), 16))
            tries_with_source.append((tries[-1], sent))

    if not tries_with_source:
        return ""  # no sentence contains this answer: not usable

    scored = []
    for raw, source in tries_with_source:
        clue = _tidy(_clean_gap(raw), outlet)
        if not clue:
            continue
        clue = clue[0].upper() + clue[1:]
        if _valid(clue, answer):
            scored.append((clue_quality(clue) + _edge_score(source, answer), clue))
    if scored:
        scored.sort(key=lambda x: -x[0])
        clue = scored[0][1]
        return clue

    # Last resort: keep the headline but drop the masked leftovers.
    fallback = _tidy(_trim_words(_mask(title, answer), 10), outlet)
    fallback = (fallback[:1].upper() + fallback[1:]) if fallback else ""
    if _valid(fallback, answer):
        return fallback
    return ""
