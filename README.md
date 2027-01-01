# News crossword engine

Two agents: one builds a 9x9 news crossword with eight connected words, one plays it
as three fixed personas. The creator improves itself from the play records alone, and
one command runs the five training rounds and the final run.

Built for the dubdub AI Engineer (Intern, Content Engine) assignment.

## Run it

    python3 run.py                 # five rounds + final run, from the committed news cache
    python3 run.py --fetch         # refresh news from the network first
    python3 run.py --final-days 2026-12-29,2026-12-31,2027-01-02

A clone reproduces the committed numbers exactly: every seed is derived from the run seed
in the config, and no step depends on wall-clock time or on the machine. Days with no
cached news are skipped with a note, so `python3 run.py` works offline even before the
last news day exists; add `--fetch` to download it first. A full run takes about two
minutes.

No dependencies outside the Python standard library. No API keys, no accounts, no
signup. `trafilatura` is used if it happens to be installed, and the engine falls back
to its own extractor if not.

Outputs:

    puzzles/final-1.json, final-2.json, final-3.json   the three deliverable puzzles
                                                       (final-3 is built from the day
                                                       before submission, as the brief asks)
    runs/improvement_log.json                          one entry per round, written by the code
    runs/improvement_log.md                            the same log as a table
    runs/round-<n>.json                                every training puzzle with its plays

Check any file the way the brief asks:

    python3 check_puzzle.py puzzles/final-1.json

## How it works

`news.py` reads one day of news from Google News RSS, queried per beat with an explicit
India-day window, so it gets that day's headlines rather than today's. Each item's
Google News link is decoded to the publisher URL and the article text is fetched. Every
day is cached under `cache/news/<date>.json`, which is committed, so a reviewer can
rerun the engine offline and get the same numbers.

`answers.py` turns the day into candidate answers: single words of 3-9 letters that
appear in the news, each with the sentence that supports it. Verb forms, adverbs and
generic news words are rejected, and a common noun only survives if it made a headline.

`grid.py` builds the board in two steps, the way a constructor works: generate a legal
9x9 slot layout (eight slots, each crossing another, no accidental two-letter runs),
then fill the slots with eight words whose crossing letters agree. The numbering follows
`check_puzzle.py` exactly.

`clues.py` writes each clue by masking the answer out of the sentence it came from. How
much of that sentence survives is the creator's main difficulty lever.

`player.py` is the player agent. Three personas, each with the brief's miss limit. A
persona reads every headline and only the full articles in its own beat, finds the story
a clue is about, then names the thing in that story the clue leaves out. It says nothing
when no story matches or when two candidates look equally good, and it stops at its miss
limit. It never sees the answers.

`creator.py` is the learning loop. For each persona it fits

    solved ~= 8 * sigmoid((visibility_index - threshold) * steepness)

where `visibility_index` measures how much of a puzzle's evidence that persona can
actually read: the share of answers whose evidence is in a headline (everyone sees
headlines) or in the persona's own beat (it reads those articles in full), mixed with how
much of the source sentence the clue gives away. Only play records feed the fit. The
creator builds a puzzle, plays it, and if the personas miss the 5-6 band it adjusts its
construction settings and rebuilds; every attempt is a real play, so every attempt is
evidence the model learns from.

## Layout

    news.py answers.py grid.py clues.py player.py creator.py run.py
    check_puzzle.py            provided with the assignment
    sample_puzzle.json         provided with the assignment
    cache/news/<date>.json     the news each run used
    puzzles/final-*.json       the three final puzzles
    runs/                      the improvement log and every training round
    WRITEUP.md                 one page: choices, results, limits
    DEFENCE.md                 plain explainer for a walkthrough, with code pointers
