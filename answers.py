"""Turning a day of news into crossword answers.

An answer is a single word, 3-9 letters, that appears in that day's news and has
a sentence of evidence behind it.  The creator's policy decides which answers it
is allowed to use: where the evidence may come from (headline / article / either),
how many stories must mention the word, how long it may be, and whether only
names are allowed.

Answer quality is filtered hard, because a crossword with junk answers is not
worth playing: no verb forms, no adverbs, no generic news words, and a common
noun only survives if it made a headline.
"""
from __future__ import annotations

import math
import os
import re

STOPWORDS = set(
    """the a an and or but if then than that this these those there here what which who whom
    whose when where why how all any both each few more most other some such no nor not only
    own same so too very can will just should now from into over after before again further
    once during above below between under about against because while with without within
    through off out up down on in at by for to of as is are was were be been being has have
    had do does did doing would could may might must shall its it he she they we you i his
    her their our your my me him them us
    """.split()
)

GENERIC = set(
    """said says say told tells report reports reported new news latest live update updates
    today yesterday tomorrow week weeks year years day days month months time times
    first second third fourth fifth last next one two three four five six seven eight nine ten
    also still even back top big bigger huge large small many much more less most best worst
    match matches game games team teams player players win wins won loss losses draw
    season final finals cup league champion champions title titles score scores scoring
    event events world national international global local state city country
    company companies government minister ministers leader leaders official officials
    people person group groups plan plans deal deals study studies number numbers
    police court case cases law laws party parties election elections vote votes
    market markets stock stocks price prices rate rates bank banks fund funds money
    film films movie movies star stars show shows song songs album albums music
    actor actors actress actresses director directors producer producers box office
    season episode episodes release releases trailer trailers collection
    makes make made takes take taken gives given gets got keeps kept leads lead led
    beats beat sets set hits hit slumps slump urges urge smashes smash breaks break
    holds hold lands land signs sign joins join returns return faces face calls call
    asks ask warns warn adds add finds find becomes become became comes come goes go
    brings bring puts put launched launches launch launched announced announces
    biggest historic senior junior middle south north east west southern northern
    eastern western central major minor earlier later former future current
    total full half whole part million billion thousand crore lakh lakhs percent
    monday tuesday wednesday thursday friday saturday sunday
    january february march april may june july august september october november december
    access debut playoff playoffs highlights women men here there where when which who why
    please average region regions period periods update updates video videos photo photos
    home homes house houses general agency agencies agents secure data report reports
    see seen seen ice win wins lose loses play plays run runs hit hits miss misses
    year years month months day days week weeks morning evening night nights
    first last next best top new old big small high low long short full part
    click read watch subscribe follow share comment comments story stories article articles
    thing things way ways case cases point points side sides place places
    man men woman boy girl kid son dad mom mother father brother sister family
    usa uk eu un us america europe asia world global national regional
    open close start end begin stop rise fall grow drop gain lose keep hold
    good bad better worse great small large long short high low young old new
    today tonight weekend weekday morning evening night noon
    """.split()
)

# Words that read badly as crossword answers: verb forms, adverbs, superlatives.
BAD_SUFFIX = re.compile(r"(?:ED|ING|LY|EST|OUS|ALLY)$")
GOOD_EXCEPTIONS = {"BUILDING", "MEETING", "RULING", "CEILING", "WEDDING", "MORNING", "EVENING"}

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]{1,12}")
TITLE_STOP = set(
    """a an the of in on at to for from with by and or but as is are was were be
    after before over under into out up down how why what when who""".split()
)


def _load_common() -> set[str]:
    """The 10k most common English words, used only to demote dull answers.

    A news crossword wants names and distinctive nouns, not "KNOW" or "ACROSS".
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "common_words.txt")
    try:
        with open(path, encoding="utf-8") as f:
            return {w.strip().upper() for w in f if len(w.strip()) > 2}
    except OSError:
        return set()


COMMON_WORDS = _load_common()


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])", text)
    return [p.strip() for p in parts if len(p.strip()) > 25]


def _norm(tok: str) -> str:
    return re.sub(r"[^A-Z]", "", tok.upper())


def _title_is_titlecase(title: str) -> bool:
    words = [w for w in TOKEN_RE.findall(title) if w.lower() not in TITLE_STOP]
    if len(words) < 4:
        return False
    return sum(1 for w in words if w[0].isupper()) / len(words) > 0.75


def proper_words(items: list[dict]) -> set[str]:
    """Words that behave like names: capitalised mid-sentence in the day's text."""
    found: set[str] = set()
    for item in items:
        for text in (item.get("body", "") or "", item.get("title", "") or ""):
            for m in re.finditer(r"[A-Za-z][A-Za-z'\-]{1,12}", text):
                tok = m.group(0)
                before = text[: m.start()].rstrip()
                if not tok[0].isupper() or not before:
                    continue
                if before[-1] in ".!?\"'(:-|\u2014":
                    continue
                found.add(_norm(tok))
    return found


def _is_name_middle(tok: str, text: str) -> bool:
    """'RUKH' in 'Shah Rukh Khan' is a fragment of a name, not an answer."""
    for m in re.finditer(r"\b([A-Z][a-zA-Z'\-]+)\s+" + re.escape(tok) + r"\s+([A-Z][a-zA-Z'\-]+)\b", text):
        return True
    return False


def build_candidates(items: list[dict]) -> list[dict]:
    """All usable answers for one news day, with the evidence behind each one."""
    names = proper_words(items)
    corpus = []
    for item in items:
        title = item.get("title", "")
        body = item.get("body", "") or ""
        corpus.append(
            {
                "item": item,
                "topic": item.get("topic", "other"),
                "title": title,
                "body": body,
                "titlecase": _title_is_titlecase(title),
                "title_tokens": {_norm(t) for t in TOKEN_RE.findall(title)},
                "body_tokens": {_norm(t) for t in TOKEN_RE.findall(body)},
                "body_sentences": _sentences(body),
            }
        )

    by_answer: dict[str, dict] = {}
    for doc in corpus:
        title_words = TOKEN_RE.findall(doc["title"])
        for tok in title_words + TOKEN_RE.findall(doc["body"]):
            word = _norm(tok)
            if not (3 <= len(word) <= 9):
                continue
            low = word.lower()
            if low in STOPWORDS or low in GENERIC:
                continue
            if BAD_SUFFIX.search(word) and word not in GOOD_EXCEPTIONS:
                continue
            if _is_name_middle(tok, doc["title"]) or _is_name_middle(tok, doc["body"][:2000]):
                continue
            in_title = word in doc["title_tokens"]
            in_body = word in doc["body_tokens"]
            if not (in_title or in_body):
                continue
            proper = word in names or (
                not doc["titlecase"]
                and any(t[0].isupper() and _norm(t) == word and i > 0 for i, t in enumerate(title_words))
            )
            # A common noun that never reached a headline is body noise; only names
            # earn their place from article-only evidence.
            if not proper and not in_title:
                continue
            if in_title:
                sentence = doc["title"]
            else:
                sentence = ""
                for s in doc["body_sentences"]:
                    if re.search(r"\b" + re.escape(tok) + r"\b", s, re.I):
                        sentence = s
                        break
            if not sentence:
                continue
            fam = sum(
                1 for other in corpus if word in other["title_tokens"] or word in other["body_tokens"]
            )
            rec = {
                "answer": word,
                "topic": doc["topic"],
                "title": doc["title"],
                "outlet": doc["item"].get("outlet", ""),
                "url": doc["item"].get("url", ""),
                "published": doc["item"].get("published", ""),
                "in_title": in_title,
                "in_body": in_body,
                "proper": proper,
                "common": (not proper) and word in COMMON_WORDS,
                "familiarity": fam,
                "sentence": sentence,
                "body_sentences": doc["body_sentences"][:25],
            }
            if word.endswith("S") and word[:-1] in {w for w in by_answer}:
                continue
            prev = by_answer.get(word)
            if prev is None or _evidence_score(rec) > _evidence_score(prev):
                by_answer[word] = rec
    return list(by_answer.values())


def _evidence_score(c: dict) -> float:
    return (
        2.0 * c["in_title"]
        + 1.0 * c["proper"]
        + 0.4 * math.log1p(c["familiarity"])
        + 0.1 * (len(c["sentence"]) < 140)
    )


def _edge(sentence: str, answer: str) -> float:
    """How cleanly the answer can be masked out of its own sentence."""
    words = sentence.split()
    if not words:
        return 0.0
    low = answer.lower()
    for i, w in enumerate(words):
        if low in re.sub(r"[^a-z]", "", w.lower()):
            if i <= 1 or i >= len(words) - 2:
                return 1.0
            if i <= 3 or i >= len(words) - 4:
                return 0.5
            return 0.0
    return 0.0


def salience(c: dict) -> float:
    """How good a crossword answer this would be, independent of difficulty."""
    return (
        1.4 * c["proper"]
        + 1.0 * c["in_title"]
        + 0.5 * math.log1p(c["familiarity"])
        + 0.6 * (5 <= len(c["answer"]) <= 8)
        - 0.8 * (len(c["answer"]) > 8)
    )


def filter_for_policy(cands: list[dict], policy: dict) -> list[dict]:
    out = []
    for c in cands:
        if not (policy["min_answer_length"] <= len(c["answer"]) <= policy["max_answer_length"]):
            continue
        if c["familiarity"] < policy["min_familiarity"]:
            continue
        src = policy["answer_source"]
        if src == "title" and not c["in_title"]:
            continue
        if src == "body" and not c["in_body"]:
            continue
        if policy.get("proper_only") and not c["proper"]:
            continue
        if policy.get("exclude_common", True) and c.get("common"):
            continue
        if not c["url"].startswith("http"):
            continue
        out.append(c)
    return out


def select_answers(cands: list[dict], policy: dict, rng, used: set[str] | None = None,
                   size: int = 8) -> list[dict]:
    """Build a pool of candidate answers honouring the policy's topic quota.

    The grid builder needs more than eight options to choose from, so by default
    the creator asks for a pool several times the puzzle size.
    """
    used = set(used or ())
    pool = [c for c in filter_for_policy(cands, policy) if c["answer"] not in used]
    pool.sort(key=lambda c: (-salience(c), c["answer"]))
    picked: list[dict] = []
    taken: set[str] = set()
    used_urls: set[str] = set()

    bias = policy.get("headline_bias", 0.5)

    def take(topic: str, n: int) -> None:
        local = [
            c
            for c in pool
            if c["topic"] == topic and c["answer"] not in taken and c["url"] not in used_urls
        ]
        # headline_bias 0 -> prefer answers only the in-beat reader can see;
        # headline_bias 1 -> prefer answers whose evidence is in a headline, which
        # every persona reads.
        local.sort(key=lambda c: -(salience(c) + (2 * bias - 1) * (2.0 if c["in_title"] else 0.0)))
        for c in local:
            if n <= 0:
                break
            picked.append(c)
            taken.add(c["answer"])
            used_urls.add(c["url"])
            n -= 1

    for topic, n in policy["topic_quota"].items():
        take(topic, n * max(1, size // 8))
    for c in pool:  # top up if a beat could not fill its quota
        if len(picked) >= size:
            break
        if c["answer"] not in taken and c["url"] not in used_urls:
            picked.append(c)
            taken.add(c["answer"])
            used_urls.add(c["url"])
    rng.shuffle(picked)
    return picked
