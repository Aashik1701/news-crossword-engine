# Defence pack

For the walkthrough. Plain language, and every claim points at the code so it can be
checked while talking. Read the four "hardest to explain" notes at the end first: those are
the places a reviewer is most likely to push, and the honest answer beats a polished one.

## 1. What each persona can and cannot see, and why

Three personas, fixed, defined in `player.py:20`. Each has a beat, a miss limit taken
straight from the brief (3, 4 and 6 misses in a row), and a small patience multiplier.

What they read is set in `player.py:55` (`build_memory`): every persona reads **every
headline** of that day. For a story in its own beat it also reads the **article body**;
for every other story it gets the headline only. That is the whole information asymmetry,
and it is the only reason the personas behave differently.

A persona then plays like this (`player.py:102`, `play`): for each clue it finds the
sentence in what it read that best matches the clue's words, then names the word in that
sentence the clue leaves out, filtered by the letters already on the board from solved
words. It guesses only when the sentence match is clear (`player.py:175`,
`MIN_SENTENCE_MATCH = 0.45`); otherwise it passes, and it passes on the clue it understands
least rather than an arbitrary one. Passing counts as a miss, per the brief, so enough
passes and the persona gives up.

The point to say out loud: an answer whose evidence only exists in an article body is
invisible to two of the three personas. That is not a bug, it is the difficulty.

## 2. Why a difficulty model replaced a fixed ladder

A ladder says "if too hard, take answers from headlines". I had that, and it does not work,
because the same setting means different things on different days: some days the news is
full of readable names, some days it is not. The ladder was measuring the setting; the
model measures the result.

The model is in `creator.py:97` (`DifficultyModel`). For each persona it fits

    solved ≈ 8 · sigmoid((visibility_index − threshold) · steepness)

`visibility_index` is computed per puzzle in `creator.py:70` (`puzzle_features`): how much
of the evidence that persona can actually read (answers whose evidence is in a headline, or
in its own beat) mixed with how much of the source sentence the clue gives away. The fit is
a small grid search over two numbers per persona (`creator.py:123`), with two prior
observations so the curve is sane before any round has been played. `update`
(`creator.py:141`) is called with what the personas actually did.

The loop that uses it is `creator.py:292` (`build_tuned`): build a puzzle, play it, and if
the three personas are not all in 5-6, adjust and rebuild, up to 14 times. Every attempt is
a real play of a real puzzle, so every attempt is training data.

## 3. What I tried and backed out

- **An LLM writing the clues.** Better prose, but the run would need a key and an account,
  and the numbers would stop being reproducible by whoever reads the repo.
- **Filtering promotional sentences out of clue sources.** Starved the answer pool; the
  builder ground to a halt. Reverted.
- **Forcing the grid layout to follow the preferred answers.** Slower, no clear gain.
  Reverted.
- **Excluding common English words as answers outright.** Made the band worse on days with
  few names, so it is only a demotion in the ranking (`answers.py:244`, the `common` term).

## 4. Where the player is unlike a real person

It has no world knowledge: it can only guess words it read that day, so it misses famous
answers the news did not spell out, and it never solves from memory or a lucky guess. It
does not know crossword conventions (a plural clue wants a plural answer). It matches words
rather than meaning, so a misdirecting clue beats it more easily than it would beat a
person. Its patience is uniform: a real fan gets stuck on one clue, mine moves on. It is
deterministic, so a persona's skill never varies day to day.

## 5. Honest weak spots, and how to answer them

**"Your clues read like clipped news, not crossword clues."** True, and it is the weakest
part. They are extractive by design: a news sentence with the answer masked out
(`clues.py:160`). I pick the candidate sentence that leaves the cleanest phrase
(`clues.py:137`, `_edge_score`), but a rule-based system cannot rewrite a sentence. An LLM
would fix exactly that, and I chose not to depend on one because the run must reproduce
without a key.

**"Round 5 leaves current affairs at 4 of 8."** That day had too few usable
current-affairs stories, so the puzzle could only carry one; that persona read nothing in
full for the other seven. It is a thin-news day, not a broken loop, and it is the honest
limit of "answers must come from that day's news".

**"Rebuild counts vary wildly (1 to 14)."** Those are the creator's attempts to reach the
band on that day's news. A day with rich, readable news lands first try; a thin day takes
many. That variation is the honest signal about the news, not a flaky system.

**"Some answers are dull."** Yes: `KNOW`, `SERIES`, `ACROSS` are technically from the day's
news and pass the filters, but a person would not choose them. Names are preferred
(`answers.py:244`), and there is a list of common words that demotes the rest.

**"Is the improvement real, or is it you tuning until the numbers looked good?"** The
numbers come from the committed run: `runs/improvement_log.json` is written by `run.py`,
one entry per round, including what changed and why. A fresh clone reproduces them
byte-for-byte (`git status` is clean after `python3 run.py`), so the log is the run, not a
transcript of it.

## 6. The four hardest things to explain, so rehearse these

1. **The sigmoid and its two parameters.** Say it simply: "each persona has a threshold for
   how much of the evidence they need to see before they start solving; the creator fits
   that threshold from what they actually did." If pushed on the maths: two numbers per
   persona, fitted by trying values and keeping the best fit, with two prior points so it
   behaves sensibly before any round.
2. **Why one round takes 14 rebuilds.** Because the creator refuses to ship a puzzle whose
   personas are outside 5-6 if it can find one inside. On a thin day it runs out of
   attempts and ships the closest. Say which day and why rather than defending the number.
3. **The player's sentence matching.** "It looks for the sentence in what it read that
   shares the most words with the clue, and if nothing shares enough it passes." That is
   `player.py:102`, and the 0.45 bar is `player.py:175`.
4. **What "the creator improves" means when it also rebuilds within a round.** Both are
   true: across rounds it fits the thresholds; within a round it uses that model to search
   constructions. The learning is the model; the search is just it using what it learned.

## 7. Where to look in the code

    news.py:222     fetch_day        one news day, cached
    answers.py:137  build_candidates  words + the sentence that supports each
    grid.py:97      make_patterns     the eight-slot layout
    grid.py:145     fill              words into slots, crossings must agree
    clues.py:160    make_clue         mask the answer out of its own sentence
    player.py:102   play              one persona, one puzzle
    creator.py:70   puzzle_features   what the personas can see
    creator.py:97   DifficultyModel   the two fitted numbers per persona
    creator.py:292  build_tuned       build, play, adjust, rebuild
    run.py:70       run               five rounds, then the final run
