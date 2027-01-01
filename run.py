"""One command: five self-improvement rounds, then the final run.

    python run.py                # uses the committed news cache (offline, reproducible)
    python run.py --fetch        # refresh any missing news days first
    python run.py --rounds 5 --final-days 2026-12-29,2026-12-31,2027-01-02

Writes:
    runs/improvement_log.json   machine-readable log, one entry per round
    runs/improvement_log.md     the same log as a table
    runs/round-<n>.json         full puzzle + plays for every training round
    puzzles/final-<n>.json      the three deliverable puzzles
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys

import check_puzzle
import creator
import news
import player

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = {
    "train_days": ["2026-12-20", "2026-12-22", "2026-12-24", "2026-12-26", "2026-12-28"],
    "final_days": ["2026-12-29", "2026-12-31", "2027-01-02"],
    "seed": 20270101,
}


def _per_word(puzzle: dict) -> dict:
    out = {}
    for w in puzzle["words"]:
        solved_by = [
            p["persona"]
            for p in puzzle["plays"]
            if any(a["word"] == w["id"] and a["guess"] == w["answer"] for a in p["attempts"])
        ]
        out[w["id"]] = {
            "answer": w["answer"],
            "topic": w["topic"],
            "clue": w["clue"],
            "in_title": w["answer"].lower() in w["source"]["title"].lower(),
            "solved_by": solved_by,
        }
    return out


def _summary(puzzle: dict) -> dict:
    return {
        p["persona"]: {
            "words_solved": p["words_solved"],
            "gave_up": p["gave_up"],
            "misses": sum(1 for a in p["attempts"] if a["guess"] != _answer_of(puzzle, a["word"])),
        }
        for p in puzzle["plays"]
    }


def _answer_of(puzzle: dict, wid: str) -> str:
    for w in puzzle["words"]:
        if w["id"] == wid:
            return w["answer"]
    return ""


def run_one_final(date: str, puzzle_id: str, seed: int, fetch: bool) -> dict:
    """Build one final puzzle with the model from the existing log.

    Used when a day's news only exists later (the day before the deadline), so the
    training rounds do not have to be repeated.
    """
    path = os.path.join(ROOT, "runs", "improvement_log.json")
    with open(path, encoding="utf-8") as f:
        log = json.load(f)
    model = creator.DifficultyModel.from_dict(log["rounds"][-1]["model_after"])
    day = news.fetch_day(date, refresh=fetch) if fetch else news.load_day(date)
    rng = random.Random(f"{seed}-{puzzle_id}")
    puzzle, feats, policy, in_band, tried = creator.build_tuned(day, model, rng, puzzle_id)
    if puzzle is None:
        raise RuntimeError(f"no puzzle could be built for {date}")
    os.makedirs(os.path.join(ROOT, "puzzles"), exist_ok=True)
    with open(os.path.join(ROOT, "puzzles", f"{puzzle_id}.json"), "w", encoding="utf-8") as f:
        json.dump(puzzle, f, indent=1, ensure_ascii=False)
    errs = check_puzzle.check(puzzle)
    solved = {p["persona"]: p["words_solved"] for p in puzzle["plays"]}
    print(f"{puzzle_id}  {date}  attempts={len(tried)}  e={policy['easiness']:.2f}  solved={solved}")
    print("check_puzzle:", errs or "PASS")
    result = {"puzzle_id": puzzle_id, "news_date": date, "plays": _summary(puzzle)}
    log.setdefault("final_run", {"news_days": [], "results": []})
    log["final_run"]["results"] = [r for r in log["final_run"]["results"] if r["puzzle_id"] != puzzle_id]
    log["final_run"]["results"].append(result)
    log["final_run"]["results"].sort(key=lambda r: r["puzzle_id"])
    log["final_run"]["news_days"] = [r["news_date"] for r in log["final_run"]["results"]]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1)
    with open(os.path.join(ROOT, "runs", "improvement_log.md"), "w", encoding="utf-8") as f:
        f.write(render_markdown(log))
    _write_results_block(log)
    return log


def run(train_days: list[str], final_days: list[str], seed: int, fetch: bool,
        reuse_model: bool = False) -> dict:
    os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "puzzles"), exist_ok=True)

    def _have(d: str) -> bool:
        return os.path.exists(os.path.join(news.CACHE_DIR, f"{d}.json"))

    missing = [d for d in train_days + final_days if not _have(d)]
    if missing and not fetch:
        print("no cached news for:", ", ".join(missing), "- skipping those days")
        print("(run with --fetch to download them first)")
    train_days = [d for d in train_days if _have(d)]
    final_days = [d for d in final_days if _have(d)]
    if not train_days:
        raise SystemExit("no training days available; run python3 run.py --fetch")

    days = {}
    for d in train_days + final_days:
        days[d] = news.fetch_day(d, refresh=fetch) if fetch else news.load_day(d)

    model = creator.DifficultyModel()
    log = {"rounds": [], "final_run": None, "model": "solved ~= 8 * sigmoid((index - t) * k)"}
    if reuse_model:
        with open(os.path.join(ROOT, "runs", "improvement_log.json"), encoding="utf-8") as f:
            previous = json.load(f)
        model = creator.DifficultyModel.from_dict(previous["rounds"][-1]["model_after"])
        log["rounds"] = previous["rounds"]
    all_errors: list[str] = []

    for i, date in enumerate([] if reuse_model else train_days, start=1):
        rng = random.Random(f"{seed}-round-{i}")
        puzzle, feats, policy, in_band, tried = creator.build_tuned(
            days[date], model, rng, f"round-{i}"
        )
        if puzzle is None:
            raise RuntimeError(f"round {i}: no puzzle could be built for {date}")
        solved = {p["persona"]: p["words_solved"] for p in puzzle["plays"]}
        record = {
            "round": i,
            "news_date": date,
            "policy": policy,
            "features": feats,
            "candidates": tried,
            "attempts": tried,
            "attempts_to_band": len(tried),
            "predicted": model.predict(feats["visibility_index"]),
            "solved": solved,
            "plays": _summary(puzzle),
            "per_word": _per_word(puzzle),
        }
        record["predicted"] = {p: round(v, 1) for p, v in record["predicted"].items()}
        record["changes"] = creator.improve(model, record)
        record["model_after"] = model.as_dict()
        log["rounds"].append(record)

        with open(os.path.join(ROOT, "runs", f"round-{i}.json"), "w", encoding="utf-8") as f:
            json.dump(puzzle, f, indent=1)
        errs = check_puzzle.check(puzzle)
        if errs:
            all_errors += [f"round {i}: {e}" for e in errs]
        print(f"round {i}  {date}  attempts={len(tried)}  e={policy['easiness']:.2f}  solved={solved}")

    final_puzzles = []
    for i, date in enumerate(final_days, start=1):
        rng = random.Random(f"{seed}-final-{i}")
        puzzle, feats, policy, in_band, tried = creator.build_tuned(
            days[date], model, rng, f"final-{i}"
        )
        if puzzle is None:
            raise RuntimeError(f"final {i}: no puzzle could be built for {date}")
        final_puzzles.append(puzzle)
        with open(os.path.join(ROOT, "puzzles", f"final-{i}.json"), "w", encoding="utf-8") as f:
            json.dump(puzzle, f, indent=1, ensure_ascii=False)
        errs = check_puzzle.check(puzzle)
        if errs:
            all_errors += [f"final-{i}: {e}" for e in errs]
        solved = {p["persona"]: p["words_solved"] for p in puzzle["plays"]}
        print(f"final {i}  {date}  attempts={len(tried)}  e={policy['easiness']:.2f}  solved={solved}")

    log["final_run"] = {
        "news_days": final_days,
        "results": [
            {"puzzle_id": p["puzzle_id"], "news_date": p["news_date"], "plays": _summary(p)}
            for p in final_puzzles
        ],
    }
    log["check_puzzle_errors"] = all_errors
    log["training_progression"] = [
        {"round": r["round"], "news_date": r["news_date"], "predicted": r["predicted"], "solved": r["solved"]}
        for r in log["rounds"]
    ]

    with open(os.path.join(ROOT, "runs", "improvement_log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1)
    with open(os.path.join(ROOT, "runs", "improvement_log.md"), "w", encoding="utf-8") as f:
        f.write(render_markdown(log))
    _write_results_block(log)
    return log


def _write_results_block(log: dict) -> None:
    """Keep the one-pager's numbers in step with the run that produced them."""
    path = os.path.join(ROOT, "WRITEUP.md")
    if not os.path.exists(path):
        return
    rows = ["| round | news day | sports | entertainment | current affairs | rebuilds to land |",
            "| --- | --- | --- | --- | --- | --- |"]
    for r in log["rounds"]:
        s = r["solved"]
        rows.append(
            f"| {r['round']} | {r['news_date']} | {s['sports_fan']}/8 | "
            f"{s['entertainment_fan']}/8 | {s['current_affairs_fan']}/8 | {r['attempts_to_band']} |"
        )
    if log.get("final_run"):
        rows += ["", "| final puzzle | news day | sports | entertainment | current affairs | rebuilds to land |",
                 "| --- | --- | --- | --- | --- | --- |"]
        for r in log["final_run"]["results"]:
            p = r["plays"]
            rows.append(
                f"| {r['puzzle_id']} | {r['news_date']} | {p['sports_fan']['words_solved']}/8 | "
                f"{p['entertainment_fan']['words_solved']}/8 | {p['current_affairs_fan']['words_solved']}/8 | - |"
            )
    body = "\n".join(rows)
    text = open(path, encoding="utf-8").read()
    start, end = text.index("<!-- RESULTS:START -->"), text.index("<!-- RESULTS:END -->")
    text = text[:start] + "<!-- RESULTS:START -->\n" + body + "\n" + text[end:]
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def render_markdown(log: dict) -> str:
    lines = [
        "# Improvement log",
        "",
        "Generated by `run.py`. One entry per round, written from the play records the "
        "player agent produced; nothing here is typed by hand.",
        "",
        "| round | news day | easiness | sports | entertainment | current affairs | what changed and why |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in log["rounds"]:
        s = r["solved"]
        ch = r["changes"][0] if r["changes"] else {}
        lines.append(
            f"| {r['round']} | {r['news_date']} | {r['policy']['easiness']:.2f} | "
            f"{s['sports_fan']}/8 | {s['entertainment_fan']}/8 | {s['current_affairs_fan']}/8 | "
            f"{ch.get('why', 'no change')} |"
        )
    lines += ["", "## Why each change was made", ""]
    for r in log["rounds"]:
        lines.append(f"**Round {r['round']} ({r['news_date']})**")
        if not r["changes"]:
            lines.append("- no change: every persona was already in the 5-6 band")
        lines.append(f"- predicted {r['predicted']}, actually solved {r['solved']}")
        for c in r["changes"]:
            lines.append(f"- `{c['knob']}` {c['from']} -> {c['to']}: {c['why']}")
        for d in r.get("diagnosis", [])[:4]:
            lines.append(f"- observed: {d}")
        lines.append("")
    if log.get("final_run"):
        lines += ["## Final run (unseen news days)", "", "| puzzle | news day | sports | entertainment | current affairs |", "| --- | --- | --- | --- | --- |"]
        for r in log["final_run"]["results"]:
            p = r["plays"]
            lines.append(
                f"| {r['puzzle_id']} | {r['news_date']} | {p['sports_fan']['words_solved']}/8 | "
                f"{p['entertainment_fan']['words_solved']}/8 | {p['current_affairs_fan']['words_solved']}/8 |"
            )
    lines += ["", f"check_puzzle.py errors: {log.get('check_puzzle_errors') or 'none'}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--train-days", default=",".join(CONFIG["train_days"]))
    ap.add_argument("--final-days", default=",".join(CONFIG["final_days"]))
    ap.add_argument("--seed", type=int, default=CONFIG["seed"])
    ap.add_argument("--fetch", action="store_true", help="refresh news from the network first")
    ap.add_argument("--reuse-model", action="store_true",
                    help="skip training and reuse the model fitted in runs/improvement_log.json")
    ap.add_argument("--only-final", default="",
                    help="build just this news day as the final puzzle (needs --reuse-model)")
    ap.add_argument("--puzzle-id", default="final-3", help="puzzle id to give --only-final")
    args = ap.parse_args()

    train_days = [d for d in args.train_days.split(",") if d][: args.rounds]
    final_days = [d for d in args.final_days.split(",") if d]
    if args.only_final:
        log = run_one_final(args.only_final, args.puzzle_id, args.seed, args.fetch)
    elif args.reuse_model:
        log = run(train_days, final_days, args.seed, args.fetch, reuse_model=True)
    else:
        log = run(train_days, final_days, args.seed, args.fetch)
    if log["check_puzzle_errors"]:
        print("VALIDATION FAILED:", log["check_puzzle_errors"])
        return 1
    print("\nall puzzle files pass check_puzzle.py")
    print("log: runs/improvement_log.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
