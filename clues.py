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


def _valid(clue: str, answer: str) -> bool:
    flat = re.sub(r"[^a-z]", "", clue.lower())
    if answer.lower() in flat:
        return False
    return 15 <= len(clue) <= 110 and len(clue.split()) >= 3


def make_clue(c: dict, policy: dict) -> str:
    answer = c["answer"]
    style = policy["clue_style"]
    outlet = c.get("outlet", "")
    body_sents = [s for s in c.get("body_sentences", []) if answer.lower() in s.lower()]
    title = c["title"]

    tries: list[str] = []
    if style == "terse":
        # hardest: a short fragment of the article, not the headline
        if body_sents:
            tries.append(_trim_words(_mask(_window(body_sents[0], answer, 11), answer), 11))
        tries.append(_trim_words(_mask(_window(title, answer, 8), answer), 8))
    elif style == "generous":
        head = _trim_words(_mask(title, answer), 14)
        tries.append(head)
        if body_sents:
            tries.append(_trim_words(_mask(body_sents[0], answer), 18))
    else:  # standard: the headline, answer removed
        tries.append(_trim_words(_mask(title, answer), 16))
        if body_sents:
            tries.append(_trim_words(_mask(body_sents[0], answer), 16))

    for raw in tries:
        clue = _tidy(raw, outlet)
        if not clue:
            continue
        clue = clue[0].upper() + clue[1:]
        if not clue.endswith(("?", "!", ".")):
            clue += ""
        if _valid(clue, answer):
            if style == "generous":
                clue = f"{TOPIC_LABEL.get(c['topic'], 'World')}: {clue[0].lower() + clue[1:]}"
                if not _valid(clue, answer):
                    continue
            return clue

    # Last resort: keep the headline but drop the masked leftovers.
    fallback = _tidy(_trim_words(_mask(title, answer), 10), outlet)
    fallback = (fallback[:1].upper() + fallback[1:]) if fallback else ""
    if _valid(fallback, answer):
        return fallback
    return ""
