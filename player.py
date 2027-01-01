"""The player agent.

Three fixed personas, each with a different reading habit and a different
patience.  A persona never sees the answers and has no memory between puzzles:
it reads that day's news (headlines everywhere, full articles only in its own
beat), then for each clue it finds the story the clue is about and names the
thing in that story that fits the letters already on the board.  It guesses only
when one candidate clearly wins; otherwise it passes, and a pass is a miss.

Miss limits come straight from the brief: sports 3 in a row, entertainment 4,
current affairs 6.
"""
from __future__ import annotations

import math
import re

MIN_SENTENCE_MATCH = 0.45

PERSONAS = {
    "sports_fan": {"topics": {"sports"}, "miss_limit": 3, "patience": 1.00},
    "entertainment_fan": {"topics": {"entertainment"}, "miss_limit": 4, "patience": 0.95},
    "current_affairs_fan": {"topics": {"current_affairs"}, "miss_limit": 6, "patience": 1.08},
}

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]{1,12}")
FILLER = set(
    """the a an of in on at to for from with by as and or but after before over under
    into out up down is are was were be been being has have had will would can could
    this that these those its their his her our your my it he she they we you i
    says said say new latest live watch video photos report reports""".split()
)


def _tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text or "")]


def _content(text: str) -> set[str]:
    return {t.lower() for t in _tokens(text) if len(t) >= 3 and t.lower() not in FILLER}


def _proper_positions(text: str) -> dict[str, bool]:
    """word -> True if it looks like a proper noun (capitalised, not sentence-initial)."""
    out: dict[str, bool] = {}
    for m in re.finditer(r"[A-Za-z][A-Za-z'\-]{1,12}", text or ""):
        tok = m.group(0)
        before = text[: m.start()].rstrip()
        proper = tok[0].isupper() and bool(before) and before[-1] not in ".!?\"'("
        key = tok.upper()
        out[key] = out.get(key, False) or proper
    return out


def build_memory(items: list[dict], persona: dict) -> dict:
    """What this persona read today, and what it could possibly guess."""
    docs = []
    for item in items:
        in_beat = item.get("topic") in persona["topics"]
        body = item.get("body", "") if in_beat else ""
        text = item.get("title", "") + (". " + body if body else "")
        docs.append(
            {
                "title": item.get("title", ""),
                "text": text,
                "sentences": [item.get("title", "")] + [x.strip() for x in re.split(r"(?<=[.!?])\s+", body) if len(x.strip()) > 30],
                "tokens": _content(text),
                "title_tokens": {t.upper() for t in _tokens(item.get("title", ""))},
                "proper": _proper_positions(text),
                "in_beat": in_beat,
                "has_body": bool(body),
                "topic": item.get("topic"),
            }
        )
    # how often each word shows up in what this persona read today
    freq: dict[str, int] = {}
    for doc in docs:
        for word in {t.upper() for t in _tokens(doc["text"]) if 3 <= len(t) <= 9}:
            freq[word] = freq.get(word, 0) + 1
    return {"docs": docs, "freq": freq}


def _candidate_score(word: str, doc: dict, freq: dict, crossing: str) -> float:
    proper = 1.0 if doc["proper"].get(word) else 0.0
    in_title = 1.0 if word in doc["title_tokens"] else 0.0
    fam = min(1.0, math.log1p(freq.get(word, 1)) / 2.2)
    length = 1.0 if 4 <= len(word) <= 7 else 0.45
    in_beat = 1.0 if doc["in_beat"] else 0.0
    return 0.85 * proper + 0.55 * in_title + 0.30 * fam + 0.20 * length + 0.10 * in_beat


def _fits(word: str, crossing: dict[int, str]) -> bool:
    return all(word[i] == ch for i, ch in crossing.items() if i < len(word))


def _letters(word: str, r: int, c: int, down: bool) -> dict[tuple[int, int], str]:
    return {
        (r + (i if down else 0), c + (0 if down else i)): ch for i, ch in enumerate(word)
    }


def play(puzzle: dict, items: list[dict], persona_name: str) -> dict:
    """Play one puzzle as one persona.

    For each clue: find the story it is about (the persona can only search what it
    read), find the sentence inside that story the clue was cut from, and name the
    thing in that sentence the clue leaves out.  It says nothing when no story
    matches or when two candidates are equally good.
    """
    persona = PERSONAS[persona_name]
    memory = build_memory(items, persona)
    docs, freq = memory["docs"], memory["freq"]

    words = {w["id"]: w for w in puzzle["words"]}
    board: dict[tuple[int, int], str] = {}
    solved: set[str] = set()
    missed: set[str] = set()      # clues it already got wrong once
    passed: set[str] = set()      # clues it has already given up on
    wrong_guesses: set[tuple[str, str]] = set()
    attempts: list[dict] = []
    streak = 0
    gave_up = False

    while len(solved) < len(words) and not gave_up:
        best_pick = None
        confidences: dict[str, float] = {}
        for wid, w in words.items():
            if wid in solved:
                continue
            if wid in missed and len(missed) < len(words) - len(solved):
                continue  # go back to it only when nothing else is left
            clue_tokens = _content(w["clue"])
            if not clue_tokens:
                continue

            # 1. which story, and which sentence of it, is this clue about?
            best_sent = None
            for doc in docs:
                for sent in doc["sentences"]:
                    sent_tokens = _content(sent)
                    hit = len(clue_tokens & sent_tokens)
                    if not hit:
                        continue
                    # Jaccard: the sentence the clue was cut from shares most of its
                    # words with the clue, a long unrelated sentence does not.
                    score = hit / len(clue_tokens | sent_tokens)
                    if best_sent is None or score > best_sent[0]:
                        best_sent = (score, sent, doc)
            if best_sent is None:
                continue
            match, sentence, doc = best_sent

            # 2. which word in that sentence does the clue leave out?
            crossing = {}
            for i in range(len(w["answer"])):
                r = w["row"] - 1 + (i if w["direction"] == "down" else 0)
                c = w["col"] - 1 + (0 if w["direction"] == "down" else i)
                if (r, c) in board:
                    crossing[i] = board[(r, c)]
            cands = []
            for tok in {t.upper() for t in _content(sentence) if 3 <= len(t) <= 9}:
                if tok.lower() in clue_tokens or not _fits(tok, crossing):
                    continue
                if (wid, tok) in wrong_guesses:
                    continue
                cands.append((_candidate_score(tok, doc, freq, crossing), tok))
            if not cands:
                continue
            cands.sort(reverse=True)
            top = cands[0][0]
            second = cands[1][0] if len(cands) > 1 else 0.0
            confidence = (match * 4.0) * (top + 0.9 * (top - second)) * persona["patience"]
            confidences[wid] = confidence
            # a guess needs the story to match the clue clearly, not just weakly
            if match < MIN_SENTENCE_MATCH:
                continue
            best_pick = max(best_pick or (0.0, None, None), (confidence, wid, cands[0][1]), key=lambda x: x[0])

        if not best_pick or best_pick[0] < 1.0:
            unsolved = [wid for wid in words if wid not in solved]
            if not unsolved:
                break
            # give up on the clue it can make least sense of, and move on to the
            # next one rather than passing on the same clue again
            fresh = [w for w in unsolved if w not in passed] or unsolved
            wid = min(fresh, key=lambda w: confidences.get(w, 0.0))
            passed.add(wid)
            attempts.append({"word": wid, "guess": ""})
            streak += 1
            if streak >= persona["miss_limit"]:
                gave_up = True
            continue

        confidence, wid, guess = best_pick
        w = words[wid]
        if guess == w["answer"]:
            solved.add(wid)
            streak = 0
            for (r, c), ch in _letters(w["answer"], w["row"] - 1, w["col"] - 1, w["direction"] == "down").items():
                board[(r, c)] = ch
        else:
            streak += 1
            missed.add(wid)
            wrong_guesses.add((wid, guess))
            if streak >= persona["miss_limit"]:
                gave_up = True
        attempts.append({"word": wid, "guess": guess})

    return {
        "persona": persona_name,
        "attempts": attempts,
        "gave_up": gave_up,
        "words_solved": len(solved),
    }
