# Elo testing

Magic Chess is measured by playing it against the engine it was derived from,
and by playing its own style layer against itself with the layer switched off.
Every game is played by `scripts/match.py` under GitHub Actions; the PGN, the
game-by-game JSON and the style statistics are attached to the workflow run as
downloadable artifacts.

## Why fixed nodes

Matches use a **fixed node budget per move** rather than a clock.

* Time-based matches on shared CI runners are noisy: the same engine can lose
  100 Elo between two runs because another vm tenant was busy.
* A node budget makes the game exactly reproducible: the same binary and the
  same opening replay to the same game.
* It measures search quality per unit of work, which is what the style layer
  changes; wall-clock strength on a user's own machine depends on the same
  code plus the same NNUE, and is not what a CI runner can measure reliably.

The budget (15000 nodes per move at the time of writing) is small enough to
fit a few hundred games into one CI job and large enough that the evaluation
matters: at 15000 nodes the engine is well past opening-book knowledge and
into real middlegame play.

## Method

* **Openings.** 52 short mainline openings, each played from both sides, so
  colour advantage is cancelled. Every round is therefore a pair of games, and
  no position is ever played twice: at a fixed node budget a repeated
  position would replay the same game and turn the confidence interval into
  fiction. `scripts/match.py` enforces that (it refuses `--rounds` larger than
  the number of openings), and every opening line is validated by python-chess.
* **Pairing.** Round *i* uses opening *i*, white and black swapped.
* **Engine settings.** `Threads=1`, `Hash=64` for both sides unless stated, so
  the comparison is about search and evaluation, not memory or parallelism.
* **Adjudication.** Games are played to a real terminal position: mate,
  stalemate, insufficient material, seventy-five-move rule, fivefold
  repetition, or the fifty-move rule with a correct claim. There is **no**
  "resign at -X" rule, which would bias the result toward the aggressor.
* **Move cap.** 250 moves per game, far beyond any real game; a game that hits
  it is reported as aborted, and any aborted game fails the job rather than
  being silently scored as a draw.

## Elo arithmetic

```
score = (wins + draws / 2) / games
elo   = -400 * log10(1 / score - 1)          # 0 or 1 is reported as +/-inf
```

The 95% confidence interval uses the normal approximation for the standard
error of a binomial proportion,

```
se    = sqrt(score * (1 - score) / games)
elo_lo, elo_hi = -400*log10(1/(score-se) - 1), -400*log10(1/(score+se) - 1)
```

which is the standard "plus-minus" reported by chess rating tools. It is
approximate — it ignores the pairing correlation between the two games of a
round — and it is quoted with that caveat rather than as a precise figure.

## The two matches

### Magic Chess vs Stockfish 19

Both engines are built from source in the same job: Magic Chess from this
repository, Stockfish 19 from tag `sf_19` at commit
`edb0d9db6731067ec50ce619ff372b463bc4dd5d`, verified with `git rev-parse`. They
are given the same network, the same hash and one thread each. The result
measures exactly one thing: the effect of the style layer and the search
changes on playing strength.

### Style ablation: `TalFactor=100` vs `TalFactor=0`

The same binary plays itself with the style layer on and off. Because both
sides share every line of code except the six knobs, this match isolates the
style layer's contribution with no build or compiler noise. It answers the
question the main match cannot: *does the Tal layer, by itself, cost or gain
strength?*

## Style statistics

`scripts/style_metrics.py` reads the PGN and reports, per engine:

| metric | definition |
| --- | --- |
| checks per 100 moves | moves that give check |
| king-zone attacks per 100 moves | moves landing on, or attacking, a square in the enemy king zone |
| pawn storms per 100 moves | pawn pushes toward the enemy king |
| moves played a pawn or more down per 100 | moves made while the mover is at least 100 cp of material down |
| % of games a pawn or more down | games in which the engine was ever 100 cp down in material |
| wins from a material-deficit game | games won after being a pawn or more down |

These are descriptive, not evaluative: they show whether the engine actually
plays the style it claims. Material is counted with standard piece values from
the PGN, not from the engine, so the numbers cannot be inflated by the style
term itself.

## Reproducing a match

```sh
python -m pip install chess
python scripts/match.py \
    --a-cmd src/magic-chess --a-name "Magic Chess" --a-opt Threads=1 --a-opt Hash=64 \
    --b-cmd sf19/src/stockfish --b-name "Stockfish 19" --b-opt Threads=1 --b-opt Hash=64 \
    --nodes 15000 --rounds 100 --concurrency 2 --seed 20260101 \
    --pgn match.pgn --json match.json
python scripts/style_metrics.py match.pgn
```

`--seed` controls opening order; everything else is deterministic for a fixed
binary. `--depth` and `--movetime` are available for spot checks, but the
reported results use nodes.

## Reading the results

* A confidence interval that contains zero means the match did not resolve a
  difference at that game count; it does not mean the engines are equal.
* 104 games (the full opening set) resolve differences of roughly 65 Elo and
  larger; smaller effects need more games or a larger opening set.
* The measured numbers, with their dates and the commit they refer to, are in
  the workflow artifacts and in the top-level report; this document describes
  the method, not the outcome.
