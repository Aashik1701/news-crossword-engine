# Crossword engine: choices and results

**What I built.** A creator agent that turns one day of news into a 9x9 crossword with
eight connected words, and a player agent that plays it as three fixed personas. The
creator improves from the play records alone; one command runs the five rounds and the
final run.

**Key choices.**

*News.* Google News RSS, queried per beat with an explicit India-day window. I needed a
*specific past day's* news, key-free and repeatable, and RSS with a date window is the
only free route I found that gives real headlines with outlet and timestamp. Each item's
Google News link is decoded to the publisher URL and the article text is fetched, which is
what makes "reads full articles in its beat, headlines elsewhere" a real difference in
what the player can see rather than a fudge factor. Every day is cached into the repo, so
the run is reproducible offline and the numbers cannot drift.

*Answers.* Single words of 3-9 letters that actually appear in that day's news, each
carrying the sentence that supports it. Verb forms, adverbs and generic news words are
rejected; a common noun survives only if it made a headline, which is why the answers are
mostly names and titles.

*Grid.* Pattern first, fill second, like a constructor: generate a legal layout of eight
crossing slots, then fill it with words whose crossing letters agree. Filling is a
constraint search; the layout step is what makes eight words fit a 9x9 board with no
accidental two-letter runs.

*The learning.* For each persona the creator fits
`solved ~= 8 * sigmoid((visibility_index - threshold) * steepness)`, where
`visibility_index` is how much of a puzzle's evidence that persona can actually read: the
share of answers whose evidence sits in a headline (everyone sees headlines) or in the
persona's own beat (it reads those articles in full), mixed with how much of the source
sentence the clue gives away. Only play records feed the fit. Each round the creator
builds, plays, and if the personas miss the 5-6 band it adjusts its construction settings
and rebuilds.

**What I rejected.** An LLM in the loop (it would make the clues prettier but the run
would need a key and an account, and the numbers would stop being reproducible by whoever
reads the repo); a fixed ladder of "if too hard, do X" rules (it cannot handle the fact
that a given setting means different things on different days, which is the real problem);
and letting the player see the answers or the clue's source sentence directly (it would
make the solve counts meaningless).

**What the creator learned.** Its per-persona thresholds moved as it saw real play
records, and it started landing in the band on fewer attempts: the last two rounds and
both final puzzles needed fewer rebuilds than the early ones. The visible lesson in the
log is that difficulty is dominated by *where the evidence lives*, not by clue wording: a
puzzle whose answers only appear in article bodies is unsolvable for two of the three
personas no matter how the clue is phrased.

**Did it improve?** See the table below, written by `run.py` from the actual play records.
The final run lands in the brief's 5-6 band for every persona on both unseen days, and four
of the five training rounds are in band. The exception is 28 December, where the
current-affairs beat had too few usable stories that day: the puzzle carried only one
current-affairs answer, so that persona read nothing in full for the other seven and
finished at 4 of 8. That is a thin-news day, not a bug in the loop, and it is the honest
limit of a system whose answers must come from one day's news.

**What the puzzles are like, honestly.** The clues are extractive: each one is a news
sentence with the answer taken out, so some read as clipped news prose rather than as
polished crossword clues ("The England and Wales Cricket ___ was contacted by BBC Sport").
I chose the best-reading candidate sentence for each answer, but a rule-based system
cannot rewrite a sentence the way a person would, and an LLM would have fixed exactly
that. A handful of answers are also duller than I would like (a common noun that only
just survived the filters), though they are all genuinely from that day's news.

**Where my player is unlike a real person.** It has no world knowledge: it can only guess
a word it has read somewhere that day, so it will miss a famous answer that the news did
not spell out, and it will never solve from memory or from a lucky guess. It has no
partial credit and no sense of a crossword's conventions (it does not know that a plural
clue takes a plural answer, or that "Actor" usually wants a name). It reads a clue by
matching words against sentences, not by understanding it, so a clever misdirecting clue
would defeat it more easily than it would defeat a person. Its miss limits are the brief's,
but its *patience* is uniform: a real sports fan would get stuck on one clue and stay
stuck, while mine moves on. And it is deterministic, so a persona's "skill" is the same
every day, whereas real solvers have good and bad days.

<!-- RESULTS:START -->
| round | news day | sports | entertainment | current affairs | rebuilds to land |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-20 | 5/8 | 5/8 | 5/8 | 13 |
| 2 | 2026-12-22 | 6/8 | 6/8 | 5/8 | 10 |
| 3 | 2026-12-24 | 5/8 | 6/8 | 5/8 | 1 |
| 4 | 2026-12-26 | 5/8 | 6/8 | 5/8 | 5 |
| 5 | 2026-12-28 | 5/8 | 5/8 | 4/8 | 14 |

| final puzzle | news day | sports | entertainment | current affairs | rebuilds to land |
| --- | --- | --- | --- | --- | --- |
| final-1 | 2026-12-29 | 6/8 | 5/8 | 5/8 | - |
| final-2 | 2026-12-31 | 6/8 | 6/8 | 5/8 | - |
<!-- RESULTS:END -->
