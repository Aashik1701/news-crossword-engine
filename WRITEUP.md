# Crossword engine: the choices and what came of them

Two agents. A creator turns one day's news into a 9x9 crossword with eight connected
words. A player plays it as three fixed personas. One command runs five rounds and the
final run, and the creator changes itself between rounds from nothing but the play
records.

## What the creator actually learns

It learns where each persona's difficulty threshold sits. For each persona it fits

    solved ≈ 8 · sigmoid((visibility_index − threshold) · steepness)

`visibility_index` measures how much of a puzzle's evidence that persona can actually
read: the share of answers whose evidence sits in a headline (every persona reads every
headline) or in that persona's own beat (it reads those articles in full), mixed with how
much of the source sentence the clue gives away. The only training signal is the play
records, and the only thing it does with them is refit those two numbers per persona.

I started with a fixed ladder instead: "if too hard, take answers from headlines; if still
too hard, make clues longer". It failed for a reason worth stating. The same setting means
different things on different days, because a day's news is not equally readable in every
beat. A ladder cannot see that; a fitted threshold can, because it is measured against
what the personas did rather than what the setting was supposed to do. The creator now
builds a puzzle, plays it, and if the personas miss the 5-6 band it adjusts and rebuilds,
with every attempt feeding the model.

## The choices behind the pieces

*News.* Google News RSS, queried per beat with an explicit India-day window, then each
item's link decoded to the publisher and the article text fetched. The alternative was a
news API, which needs a key and an account; this needs neither and still gives a specific
past day. Every day is cached into the repo, so the run reproduces offline.

*Answers.* Single words of 3-9 letters that appear in that day's news, each carrying the
sentence that supports it. Verb forms, adverbs and generic news words are rejected, and a
common noun only survives if it made a headline.

*Grid.* Pattern first, then fill: generate a legal layout of eight crossing slots, then
assign words whose crossing letters agree. Filling alone kept dead-ending on eight long
words; choosing the layout first is what makes it fit.

*Player.* Reads every headline, reads full articles only in its own beat, finds the story
a clue is about, names the thing in that story the clue leaves out, and passes when no
story matches or two candidates tie. It never sees the answers.

## What I tried and backed out

*An LLM in the loop.* It would have written better clues, and the run would have needed a
key, an account and a per-run cost, and the numbers would have stopped being reproducible
by whoever reads the repo. Not worth it for a system whose point is that the loop is real.

*Filtering promotional sentences out of clue sources.* Starved the answer pool and made
the builder grind. Reverted; the fix was to build a clue only from a sentence that
contains the answer, which was the actual bug.

*Forcing the grid layout to follow the preferred answers.* Destabilised run time with no
clear gain. Reverted.

*Excluding common English words as answers outright.* Made the band worse on days with
few names, so it is now only a demotion in the ranking, not a filter.

## Where my player is unlike a real person

It has no world knowledge: it can only guess a word it read that day, so it misses famous
answers the news did not spell out and never solves from memory or a lucky guess. It has no
partial credit and no crossword conventions - it does not know a plural clue wants a plural
answer. It matches clue words against sentences rather than understanding them, so a
misdirecting clue would beat it more easily than it would beat a person. Its patience is
uniform: a real fan sticks on one clue, mine moves on. And it is deterministic, so a
persona's skill is identical every day.

## What the puzzles are like

The clues are extractive: a news sentence with the answer taken out, so some read as
clipped news prose rather than written crossword clues. I choose the best-reading candidate
sentence for each answer, but a rule-based system cannot rewrite a sentence the way a
person would, and that is exactly what an LLM would have fixed. A few answers are duller
than I would like, though every one is genuinely from that day's news.

## Results

<!-- RESULTS:START -->
| round | news day | sports | entertainment | current affairs | rebuilds to land |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-20 | 5/8 | 5/8 | 5/8 | 13 |
| 2 | 2026-12-22 | 6/8 | 6/8 | 5/8 | 10 |
| 3 | 2026-12-24 | 5/8 | 6/8 | 5/8 | 1 |
| 4 | 2026-12-26 | 5/8 | 6/8 | 5/8 | 12 |
| 5 | 2026-12-28 | 5/8 | 5/8 | 4/8 | 14 |

| final puzzle | news day | sports | entertainment | current affairs | rebuilds to land |
| --- | --- | --- | --- | --- | --- |
| final-1 | 2026-12-29 | 6/8 | 5/8 | 5/8 | - |
| final-2 | 2026-12-31 | 6/8 | 6/8 | 5/8 | - |
<!-- RESULTS:END -->
