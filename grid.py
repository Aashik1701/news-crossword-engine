"""9x9 grid construction: a layout pattern, then a word fill.

Two steps, the way a constructor works:

1. `make_patterns` lays out eight empty slots on a 9x9 board.  Only geometry is
   decided here: slots cross each other, nothing runs off the board, no two
   parallel slots touch, and every slot's letters are the only runs on the board.
2. `fill` assigns real words to those slots so that crossing letters agree.

The numbering matches check_puzzle.py exactly: cells are scanned row by row and a
cell that starts a run (across or down) takes the next number.
"""
from __future__ import annotations

import random

SIZE = 9
WORDS = 8
WILD = "+"


def empty_grid() -> list[list[str]]:
    return [["#"] * SIZE for _ in range(SIZE)]


def to_strings(grid: list[list[str]]) -> list[str]:
    return ["".join(row) for row in grid]


def enumerate_runs(grid: list[list[str]]) -> dict[str, tuple[str, int, int, str]]:
    def at(r, c):
        return grid[r][c] if 0 <= r < SIZE and 0 <= c < SIZE else "#"

    runs, n = {}, 0
    for r in range(SIZE):
        for c in range(SIZE):
            if at(r, c) == "#":
                continue
            starts = []
            for d, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if at(r - dr, c - dc) == "#" and at(r + dr, c + dc) != "#":
                    w, y, x = "", r, c
                    while at(y, x) != "#":
                        w += at(y, x)
                        y += dr
                        x += dc
                    starts.append((d, w))
            if starts:
                n += 1
                for d, w in starts:
                    runs[f"{n}{d[0].upper()}"] = (d, r + 1, c + 1, w)
    return runs


def connected(grid: list[list[str]]) -> bool:
    cells = {(r, c) for r in range(SIZE) for c in range(SIZE) if grid[r][c] != "#"}
    if not cells:
        return False
    seen, todo = set(), [next(iter(cells))]
    while todo:
        r, c = todo.pop()
        if (r, c) in seen or (r, c) not in cells:
            continue
        seen.add((r, c))
        todo += [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]
    return seen == cells


def _can_place(grid, length: int, r: int, c: int, down: bool, require_cross: bool) -> int | None:
    dr, dc = (1, 0) if down else (0, 1)
    end_r, end_c = r + dr * (length - 1), c + dc * (length - 1)
    if not (0 <= end_r < SIZE and 0 <= end_c < SIZE):
        return None
    for rr, cc in ((r - dr, c - dc), (end_r + dr, end_c + dc)):
        if 0 <= rr < SIZE and 0 <= cc < SIZE and grid[rr][cc] != "#":
            return None
    crosses = 0
    for i in range(length):
        rr, cc = r + dr * i, c + dc * i
        if grid[rr][cc] != "#":
            crosses += 1
            continue
        for nr, nc in (((rr + 1, cc), (rr - 1, cc)) if not down else ((rr, cc + 1), (rr, cc - 1))):
            if 0 <= nr < SIZE and 0 <= nc < SIZE and grid[nr][nc] != "#":
                return None
    if require_cross and crosses == 0:
        return None
    return crosses


def _mark(grid, length, r, c, down, ch=WILD):
    dr, dc = (1, 0) if down else (0, 1)
    for i in range(length):
        grid[r + dr * i][c + dc * i] = ch


def make_patterns(lengths: list[int], rng: random.Random, want: int = 12) -> list[list[tuple]]:
    """Up to `want` legal slot layouts for these eight word lengths.

    Greedy placement with restarts: the longest slot goes down first, every next
    slot takes a random legal spot, and an attempt is thrown away if it dead-ends.
    """
    found: list[list[tuple]] = []
    seen: set[str] = set()
    order = sorted(range(len(lengths)), key=lambda i: -lengths[i])

    for _ in range(400):
        if len(found) >= want:
            break
        grid = empty_grid()
        slots: list[tuple] = []
        ok = True
        for idx in order:
            length = lengths[idx]
            spots = []
            for r in range(SIZE):
                for c in range(SIZE):
                    for down in (False, True):
                        if _can_place(grid, length, r, c, down, bool(slots)) is not None:
                            spots.append((r, c, down))
            if not spots:
                ok = False
                break
            r, c, down = spots[rng.randrange(len(spots))]
            _mark(grid, length, r, c, down)
            slots.append((r, c, down, length))
        if not ok:
            continue
        runs = enumerate_runs(grid)
        if len(runs) != len(lengths) or not connected(grid):
            continue
        key = "|".join(sorted(f"{s[0]},{s[1]},{s[2]}" for s in slots))
        if key in seen:
            continue
        seen.add(key)
        found.append(list(slots))
    return found


def _cells(slot, word: str) -> dict[tuple[int, int], str]:
    r, c, down, _ = slot
    return {(r + (i if down else 0), c + (0 if down else i)): ch for i, ch in enumerate(word)}


def fill(patterns, words: list[str], rng: random.Random, budget: int = 30000):
    """Assign words to a pattern's slots.  Returns (grid, placements) or (None, None)."""
    words = [w for w in dict.fromkeys(words) if 3 <= len(w) <= SIZE]  # keep caller's order
    nodes = [0]

    for slots in patterns:
        lengths = [s[3] for s in slots]
        pool = [w for w in words if len(w) in lengths]
        if len(pool) < len(slots):
            continue
        assign: list[str | None] = [None] * len(slots)
        used: set[str] = set()

        def constraints() -> dict[tuple[int, int], str]:
            fixed = {}
            for i, w in enumerate(assign):
                if w:
                    fixed.update(_cells(slots[i], w))
            return fixed

        def dfs(k: int) -> bool:
            if k == len(slots):
                return True
            nodes[0] += 1
            if nodes[0] > budget:
                return False
            fixed = constraints()
            best = None
            for i, slot in enumerate(slots):
                if assign[i]:
                    continue
                cands = []
                for w in pool:
                    if w in used or len(w) != slot[3]:
                        continue
                    cells = _cells(slot, w)
                    if any(fixed.get(pos) not in (None, ch) for pos, ch in cells.items()):
                        continue
                    cands.append(w)
                if not cands:
                    return False
                if best is None or len(cands) < len(best[1]):
                    best = (i, cands)
            i, cands = best
            # keep the caller's preference order: earlier in the pool wins
            for w in cands:
                assign[i] = w
                used.add(w)
                if dfs(k + 1):
                    return True
                assign[i] = None
                used.discard(w)
            return False

        if dfs(0):
            grid = empty_grid()
            placed = []
            for i, slot in enumerate(slots):
                r, c, down, _ = slot
                _mark(grid, len(assign[i]), r, c, down, assign[i][0])
                for (rr, cc), ch in _cells(slot, assign[i]).items():
                    grid[rr][cc] = ch
                placed.append((assign[i], r, c, down))
            runs = enumerate_runs(grid)
            if len(runs) == len(slots) and connected(grid):
                return [row[:] for row in grid], placed
    return None, None


def build(pool: list[str], rng: random.Random, want_patterns: int = 10, tries: int = 40):
    """Choose eight words out of `pool` that fit a legal layout.

    The layout decides the word lengths, so the pool is what makes this work: we
    generate patterns, then try to fill each one with eight different words from
    the pool whose crossing letters agree.
    """
    pool = sorted({w for w in pool if 3 <= len(w) <= SIZE})
    if len(pool) < WORDS:
        return None, None
    seen_patterns: list[list[tuple]] = []
    for _ in range(tries):
        lengths = [len(w) for w in rng.sample(pool, WORDS)]
        for pat in make_patterns(lengths, rng, want=want_patterns):
            seen_patterns.append(pat)
        grid, placed = fill(seen_patterns, pool, rng)
        if grid is not None:
            return grid, placed
    return None, None


def validate(grid: list[list[str]], words: list[dict]) -> list[str]:
    """Mirror of check_puzzle.py's grid checks, so a bad puzzle never ships."""
    errs = []
    runs = enumerate_runs(grid)
    listed = {w["id"]: (w["direction"], w["row"], w["col"], w["answer"]) for w in words}
    for k in runs.keys() | listed.keys():
        if runs.get(k) != listed.get(k):
            errs.append(f"{k}: grid has {runs.get(k)}, words has {listed.get(k)}")
    if len(runs) != WORDS:
        errs.append(f"grid has {len(runs)} runs, need {WORDS}")
    if not connected(grid):
        errs.append("words are not all connected")
    return errs


def render(grid: list[list[str]]) -> str:
    return "\n".join(" ".join("." if ch == "#" else ch for ch in row) for row in grid)
