"""The creator agent and its self-improvement loop.

A round is: read a day of news -> build a few candidate puzzles -> predict how the
three personas will do on each -> keep the one closest to the brief's 5-6 band ->
let them play it -> record what actually happened -> update the difficulty model.

The model is the thing that learns.  For each persona it fits

    solved  ~=  a + b * visibility_index

where visibility_index (0..1) is how much of a puzzle's evidence that persona can
actually read: the share of answers whose evidence is in a headline (everyone sees
headlines) or in that persona's own beat (it reads those articles in full), mixed
with how much of the source sentence the clue gives away.  Only play records feed
the fit, so after five rounds the creator is choosing its construction settings from
what the players actually did, not from a hand-written ladder.
"""
from __future__ import annotations

import json
import math
import random
import re

import answers
import clues
import grid as gridmod
import player

TARGET_LOW, TARGET_HIGH = 5, 6
TARGET = 5.5

# how the visibility index mixes the two measured features
W_VISIBLE, W_GIVEAWAY = 0.7, 0.3

POLICY_ROUND_1 = {
    "easiness": 0.15,
    "answer_source": "body",
    "clue_style": "terse",
    "min_familiarity": 1,
    "max_answer_length": 9,
    "min_answer_length": 3,
    "proper_only": False,
    "topic_quota": {"sports": 3, "entertainment": 3, "current_affairs": 2, "other": 0},
}


def policy_from_easiness(e: float) -> dict:
    """Turn one number in [0, 0.8] into the five construction knobs."""
    e = max(0.0, min(0.8, e))
    style = "terse" if e < 0.34 else ("standard" if e < 0.67 else "generous")
    return {
        "exclude_common": False,
        "easiness": round(e, 3),
        "answer_source": "mixed",
        "headline_bias": round(e, 3),
        "clue_style": style,
        "min_familiarity": 1 + int(round(e)),
        "max_answer_length": 9 - int(round(e * 2)),
        "min_answer_length": 3,
        "proper_only": False,
        "topic_quota": {"sports": 3, "entertainment": 3, "current_affairs": 2, "other": 0},
    }


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in re.findall(r"[A-Za-z]{3,}", text or "")}


def puzzle_features(puzzle: dict, meta: dict) -> dict:
    """Measured, not guessed: how readable this puzzle's evidence is."""
    words = puzzle["words"]
    n = len(words)
    visible = {}
    for pname, cfg in player.PERSONAS.items():
        seen = sum(
            1
            for w in words
            if meta[w["answer"]]["in_title"] or meta[w["answer"]]["topic"] in cfg["topics"]
        )
        visible[pname] = seen / n
    give = []
    for w in words:
        src = _tokens(meta[w["answer"]]["sentence"])
        if src:
            give.append(len(_tokens(w["clue"]) & src) / len(src))
    giveaway = sum(give) / len(give) if give else 0.0
    index = {p: W_VISIBLE * v + W_GIVEAWAY * giveaway for p, v in visible.items()}
    return {
        "visible_share": {p: round(v, 3) for p, v in visible.items()},
        "clue_giveaway": round(giveaway, 3),
        "visibility_index": {p: round(v, 3) for p, v in index.items()},
        "in_headline": sum(1 for w in words if meta[w["answer"]]["in_title"]),
    }


class DifficultyModel:
    """Per persona: solved ~= 8 * sigmoid((visibility_index - t) * k).

    The response really is a cliff, not a line: below some visibility a persona
    solves almost nothing, above it solves almost everything.  Two parameters per
    persona (a threshold t and a steepness k) are fitted by grid search on the play
    records, with two prior observations mixed in so the curve is sane before any
    round has been played.
    """

    PRIOR = [(0.15, 0.0), (0.95, 8.0)]
    K_GRID = [6, 8, 10, 12, 14, 16, 20, 26]
    T_GRID = [i / 50 for i in range(5, 96)]

    def __init__(self) -> None:
        self.points: dict[str, list[tuple[float, int]]] = {p: list(self.PRIOR) for p in player.PERSONAS}
        self.params: dict[str, tuple[float, float]] = {p: (0.72, 10.0) for p in player.PERSONAS}

    @staticmethod
    def _sigmoid(z: float) -> float:
        if z < -30:
            return 0.0
        if z > 30:
            return 1.0
        return 1.0 / (1.0 + math.exp(-z))

    def _fit_one(self, pts: list[tuple[float, int]]) -> tuple[float, float]:
        best = (0.72, 10.0)
        best_err = None
        for k in self.K_GRID:
            for t in self.T_GRID:
                err = sum((8 * self._sigmoid((x - t) * k) - y) ** 2 for x, y in pts)
                if best_err is None or err < best_err - 1e-9:
                    best_err = err
                    best = (t, k)
        return best

    def predict(self, index: dict) -> dict:
        out = {}
        for p, pts in self.points.items():
            t, k = self.params[p]
            out[p] = max(0.0, min(8.0, 8 * self._sigmoid((index[p] - t) * k)))
        return out

    def update(self, index: dict, solved: dict) -> None:
        for p in self.points:
            if p in solved and p in index:
                self.points[p].append((index[p], solved[p]))
                self.params[p] = self._fit_one(self.points[p])

    @classmethod
    def from_dict(cls, data: dict) -> "DifficultyModel":
        """Rebuild a fitted model from a log entry, so a run can continue later."""
        model = cls()
        for persona, info in (data or {}).items():
            if persona not in model.points:
                continue
            obs = info.get("observations") or []
            if obs:
                model.points[persona] = [(float(o["index"]), int(o["solved"])) for o in obs]
                model.params[persona] = (float(info["threshold"]), int(info["steepness"]))
        return model

    def as_dict(self) -> dict:
        return {
            p: {
                "threshold": round(self.params[p][0], 2),
                "steepness": self.params[p][1],
                "observations": [{"index": round(x, 3), "solved": y} for x, y in pts],
            }
            for p, pts in self.points.items()
        }


def _score_candidate(pred: dict) -> float:
    """Lower is better: distance of the weakest persona from the middle of the band."""
    return abs(min(pred.values()) - TARGET) + 0.15 * max(0.0, max(pred.values()) - TARGET_HIGH)


def build_puzzle(day: dict, policy: dict, rng: random.Random, puzzle_id: str):
    """Build one puzzle and its metadata.  Returns (puzzle, meta) or (None, error)."""
    items = day["items"]
    cands = answers.build_candidates(items)
    if len(cands) < 12:
        return None, f"only {len(cands)} candidate answers for {day['date']}"

    last_err = None
    for _ in range(8):
        pool = answers.select_answers(cands, policy, rng, size=80)
        if len(pool) < 40 and policy.get("exclude_common", True):
            policy = dict(policy, exclude_common=False)   # too few names today; allow common nouns
            pool = answers.select_answers(cands, policy, rng, size=80)
        if len(pool) < 40:
            policy = _relax(policy)
            last_err = "answer pool too small for this policy"
            continue
        by_answer = {}
        for c in pool:
            clue = clues.make_clue(c, policy)
            if clue:
                by_answer[c["answer"]] = (c, clue)
        if len(by_answer) < 40:
            last_err = f"only {len(by_answer)} answers have a usable clue"
            policy = _relax(policy)
            continue

        # hand the grid the answers in preference order, so the eight it keeps are
        # the ones the policy actually wants (headline-visible first when it is
        # trying to be easy, article-only first when it is being hard), interleaved
        # by beat so one beat cannot crowd out the others
        bias = policy.get("headline_bias", 0.5)
        ranked = sorted(
            by_answer.values(),
            key=lambda pair: -(answers.salience(pair[0]) + (2 * bias - 1) * (2.0 if pair[0]["in_title"] else 0.0)),
        )
        buckets: dict[str, list] = {}
        for c, clue in ranked:
            buckets.setdefault(c["topic"], []).append((c, clue))
        ordered = []
        while any(buckets.values()):
            for topic in list(buckets):
                if buckets[topic]:
                    ordered.append(buckets[topic].pop(0))
        g, _ = gridmod.build([c["answer"] for c, _ in ordered], rng)
        if g is None:
            last_err = "could not fit eight of these words into a 9x9 layout"
            policy = _relax(policy)
            continue

        runs = gridmod.enumerate_runs(g)
        word_records, meta = [], {}
        for wid, (direction, row, col, answer) in runs.items():
            c, clue = by_answer[answer]
            word_records.append(
                {
                    "id": wid,
                    "direction": direction,
                    "row": row,
                    "col": col,
                    "answer": answer,
                    "clue": clue,
                    "topic": c["topic"],
                    "source": {
                        "title": c["title"],
                        "url": c["url"],
                        "published_date": c["published"],
                    },
                }
            )
            meta[answer] = {
                "in_title": answer.lower() in c["title"].lower(),
                "topic": c["topic"],
                "sentence": c["sentence"],
            }
        word_records.sort(key=lambda w: (int(w["id"][:-1]), w["id"][-1]))
        counts: dict[str, int] = {}
        for w in word_records:
            counts[w["topic"]] = counts.get(w["topic"], 0) + 1
        if len(counts) < 3:
            last_err = f"layout beat mix too thin: {counts}"
            continue

        puzzle = {
            "puzzle_id": puzzle_id,
            "news_date": day["date"],
            "grid": gridmod.to_strings(g),
            "words": word_records,
            "plays": [],
        }
        errs = gridmod.validate(g, word_records)
        if errs:
            last_err = "; ".join(errs)
            continue
        return puzzle, meta
    return None, last_err


def build_best(day: dict, model: "DifficultyModel", rng: random.Random, puzzle_id: str,
               easiness_grid=(0.15, 0.3, 0.45, 0.6, 0.75), attempts_per_setting: int = 1):
    """Build several candidates, predict, keep the one closest to the 5-6 band."""
    best = None
    tried = []
    for e in easiness_grid:
        policy = policy_from_easiness(e)
        for k in range(attempts_per_setting):
            sub = random.Random(f"{rng.random()}-{e}-{k}")
            puzzle, meta = build_puzzle(day, dict(policy), sub, puzzle_id)
            if puzzle is None:
                tried.append({"easiness": e, "error": meta})
                continue
            feats = puzzle_features(puzzle, meta)
            pred = model.predict(feats["visibility_index"])
            score = _score_candidate(pred)
            tried.append(
                {
                    "easiness": e,
                    "index": feats["visibility_index"],
                    "predicted": {p: round(v, 1) for p, v in pred.items()},
                    "score": round(score, 2),
                }
            )
            if best is None or score < best[0]:
                best = (score, puzzle, feats, dict(policy))
    if best is None:
        return None, None, None, None, tried
    return best[1], best[2], best[3], best[0], tried


def build_tuned(day: dict, model: "DifficultyModel", rng: random.Random, puzzle_id: str,
                max_attempts: int = 14):
    """Build, play, and if the personas miss the 5-6 band, adjust and rebuild.

    Each attempt is a real play of a real puzzle, so every attempt is evidence the
    difficulty model learns from.  What should shrink across rounds is the number of
    attempts needed to land in the band.
    """
    e = 0.5
    best = None
    history: list[dict] = []
    for attempt in range(1, max_attempts + 1):
        policy = policy_from_easiness(e)
        puzzle, meta = build_puzzle(day, dict(policy), random.Random(rng.random()), puzzle_id)
        if puzzle is None:
            history.append({"attempt": attempt, "easiness": e, "error": meta})
            e = min(0.8, e + 0.2)
            continue
        feats = puzzle_features(puzzle, meta)
        puzzle["plays"] = [player.play(puzzle, day["items"], p) for p in player.PERSONAS]
        solved = {pl["persona"]: pl["words_solved"] for pl in puzzle["plays"]}
        model.update(feats["visibility_index"], solved)
        in_band = all(TARGET_LOW <= v <= TARGET_HIGH for v in solved.values())
        score = sum(abs(v - TARGET) for v in solved.values())
        history.append(
            {
                "attempt": attempt,
                "easiness": round(e, 2),
                "solved": solved,
                "index": feats["visibility_index"],
                "in_band": in_band,
            }
        )
        if best is None or score < best[0]:
            best = (score, puzzle, feats, dict(policy), in_band)
        if in_band:
            break
        mean = sum(solved.values()) / len(solved)
        e = min(0.8, e + 0.10) if mean < TARGET_LOW else max(0.0, e - 0.08)
    if best is None:
        return None, None, None, False, history
    return best[1], best[2], best[3], best[4], history


def improve(model: "DifficultyModel", record: dict) -> list[dict]:
    """The learning step: fold this round's play records into the model."""
    model.update(record["features"]["visibility_index"], record["solved"])
    changes = [
        {
            "knob": "difficulty_model",
            "from": "predicted " + ", ".join(f"{p}={v}" for p, v in record["predicted"].items()),
            "to": "threshold now " + ", ".join(
                f"{p}={model.params[p][0]:.2f}" for p in model.params
            ),
            "why": "observed " + ", ".join(f"{p}={v}" for p, v in record["solved"].items()),
        }
    ]
    weakest = min(record["solved"], key=lambda p: record["solved"][p])
    strongest = max(record["solved"], key=lambda p: record["solved"][p])
    if record["solved"][weakest] + 1 < record["solved"][strongest]:
        changes.append(
            {
                "knob": "topic_quota",
                "from": str(record["policy"]["topic_quota"]),
                "to": "more words in " + weakest + "'s beat next round",
                "why": f"{weakest} solved {record['solved'][weakest]}, {strongest} solved {record['solved'][strongest]}",
            }
        )
    record["diagnosis"] = _diagnose(record)
    return changes


def _diagnose(record: dict) -> list[str]:
    out = []
    for wid, info in record.get("per_word", {}).items():
        solvers = info["solved_by"]
        if not solvers:
            where = "a headline" if info["in_title"] else "the article body"
            out.append(f"{wid} {info['answer']} ({info['topic']}): nobody solved it, evidence sat in {where}")
        elif len(solvers) == 3:
            out.append(f"{wid} {info['answer']}: all three solved it")
    return out


def _relax(policy: dict) -> dict:
    """Loosen toward the middle: high easiness can starve the answer pool."""
    new = json.loads(json.dumps(policy))
    e = new.get("easiness", 0.5)
    target = e - 0.15 if e >= 0.5 else e + 0.15
    new.update(policy_from_easiness(max(0.0, min(0.8, target))))
    new["topic_quota"] = policy["topic_quota"]
    return new
