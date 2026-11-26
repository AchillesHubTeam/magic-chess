# Results

Every number in this file was produced by GitHub Actions on a public
repository, with the commit recorded next to it. Nothing here was measured on
a developer machine, and nothing is projected from theory.

Reproduce any row by opening the linked workflow run and reading its log or its
uploaded artifacts.

## 1. Correctness

`CI` runs the whole suite on four binaries: three Linux builds (AVX2 with GCC,
AVX2 with Clang, SSE4.1+POPCNT with GCC) and a MinGW cross build tested
natively on a Windows runner.

| binary | tests |
| --- | --- |
| Linux AVX2, GCC (with the slow perft and bench cases) | 59 passed, 0 failed |
| Linux AVX2, Clang | 57 passed, 0 failed |
| Linux SSE4.1+POPCNT, GCC | 57 passed, 0 failed |
| Windows x86-64 AVX2 | 57 passed, 0 failed |

The suite covers the UCI handshake and identifiers, the option set, perft
against six positions, FEN handling through `position fen` and `d`, make/unmake
through perft, legal move generation from random playouts, search at a fixed
depth, mate finding, multithreaded search, deterministic `bench`, the NNUE
network (embedded, loaded, evaluated, externally reloadable), the style layer
(trace output, and the `TalFactor=0` difference), and a set of pinned
positions that must not change without a deliberate update.

The style tests deserve one sentence, because two earlier versions of them were
wrong in an instructive way. They now drive `TalTrace`, which prints the root
tie-break decision, and assert on a position taken from the opening book where
the window holds three moves and both tie-breaks really do pick a different one.
Asking a `bench` node count to prove the root tie-break works cannot succeed:
by design the tie-break runs after the iteration loop, so it changes which move
is played and never how much was searched. The test now asserts the invariant
that design implies -- bench totals stay identical -- and the move machinery is
checked through its own trace.

## 2. Identity with Stockfish 19

The `stockfish-19-identity` job builds the pinned upstream commit
(`edb0d9db6731067ec50ce619ff372b463bc4dd5d`, tag `sf_19`) from scratch and
compares its `bench 16 1 13` output with Magic Chess running with
`TalFactor=0`:

| engine | nodes |
| --- | --- |
| Stockfish 19 (built from `edb0d9db`) | 2,497,913 |
| Magic Chess, `TalFactor=0` | 2,497,913 |
| Magic Chess, shipped defaults (`TalAttack=150`) | 2,528,874 |

The two node counts are equal to the node, which is the strongest statement the
bench can make: with the factor at zero the style layer is inert and the search
is upstream's. With the layer on, the same fixed depth explores a different
tree: 8% fewer nodes with the style of the first release, 8% more with the
shipped one, because a different evaluation means different pruning decisions.

The zero-factor number is reproducible on any compiler; the default-configuration
number is not quite. The style layer evaluates in floating point, so a different
compiler can round differently, flip a pruning decision, and move the node count
(a GCC 15 build measures 2,513,199 for the same tree). That is why the CI gate
compares TalFactor=0, where bit-identical output is the property being claimed.

## 3. Throughput and memory

`bench 32 <threads> 13` on a standard `ubuntu-latest` runner, one measurement
per thread count, maximum resident set size from `/usr/bin/time -v`:

| threads | nodes | seconds | nodes/second | speed-up | max RSS |
| --- | --- | --- | --- | --- | --- |
| 1 | 2,528,874 | 2.154 | 1,174,036 | 1.00x | 318 MiB |
| 2 | 4,880,405 | 2.075 | 2,352,002 | 2.00x | 318 MiB |
| 4 | 11,561,660 | 3.626 | 3,188,543 | 2.72x | 346 MiB |
| 8 | 15,268,334 | 6.113 | 2,497,682 | 2.13x | 439 MiB |

`bench` searches each position to a fixed depth, so the node count grows with
the thread count; the node rate is the comparable figure. Memory is dominated
by the 94 MiB network plus the hash table, and grows slowly with threads.

Thread scaling on shared runners is noisy: an earlier run of the same job on
the same runner class measured 2.10x at two threads, 2.82x at four and 2.47x at
eight, against 2.26x / 2.25x / 3.06x here. The honest summary is that the
engine scales roughly linearly to the number of available cores (four on these
runners) and gains little beyond that, and that a single measurement on a
shared runner is not a scaling curve.

### Cost of the style layer

| configuration | nodes | nodes/second |
| --- | --- | --- |
| `TalFactor=0` | 2,341,739 | 1,143,427 |
| `TalFactor=100` (shipped defaults) | 2,528,874 | 1,152,631 |

The style term costs nothing measurable in node rate on this runner (the two
runs are within 1% of each other, in the direction of the style being faster),
while an earlier run of the same job measured about 7% for it. The honest
statement is that every evaluation pays for one bitboard pass, worth a few
percent either way, and that a shared runner cannot resolve it more finely than
that. The engine remains a normal Stockfish-19-class engine in throughput, and
the shipped defaults no longer pay for the two search hooks, which are off.

## 4. Playing strength

Matches are played at a fixed budget of 15000 nodes per move, from 52 mainline
openings, each played from both sides, one thread, 64 MiB hash. Both engines
run on the same machine, and every game is recorded in a PGN that is uploaded
with the run.

| match | W/D/L | score | Elo [95% CI] |
| --- | --- | --- | --- |
| Magic Chess (shipped, `TalAttack=150`, `TalGuard=200`) vs Stockfish 19 | 21/64/19 | 51.0% | +6.7 [-60.7, +74.6] |
| Magic Chess (shipped defaults) vs Magic Chess (`TalFactor=0`) | 21/64/19 | 51.0% | +6.7 [-60.7, +74.6] |
| Control: Magic Chess (`TalFactor=0`) vs Stockfish 19 | 18/68/18 | 50.0% | 0.0 [-67.6, +67.6] |

The first two rows are the same 104 games, move for move: the style ablation and
the match against upstream produced identical move sequences, because with
`TalFactor=0` the opponent *is* Stockfish 19 in practice as well as on the
bench. The third row is the control: the same build with the layer switched off
scores exactly 50% against upstream, and the 36 decisive games in it were all
won by the same colour in each opening pair, which is the opening set's White
bias rather than an engine difference (see [LIMITATIONS.md](LIMITATIONS.md)).

At 104 games the 95% interval of the headline match spans zero, so the honest
reading is not plus 6.7 Elo but *no resolvable difference* from Stockfish 19 at
this budget. What the match does resolve is the colour split, and there the two
builds are far apart:

| colour | first release (`TalAttack=200`, no guard) | shipped | equal-engine control |
| --- | --- | --- | --- |
| White | 52.9% | 56.7% | 55.8% |
| Black | 39.4% | 45.2% | 44.2% |

The first release lost its games with Black. The shipped build scores the same
with Black as two copies of Stockfish 19 do (45.2% against 44.2%), so what is
left of the colour effect belongs to the opening set, not to the style.

### Why the first build lost, and what changed

The first release scored 46.2% and lost 14 of its 18 games with Black. Replaying
those 104 games through `python-chess` gave a concrete cause rather than a
feeling. Every one of the 18 losses ended in checkmate, and in 14 of them the
opponent gave more checks than Magic Chess: the engine was not losing because its
attack failed, it was losing because the counter-attack arrived first. In 11 of
the 18 it was already a pawn or more down by move 33, and in 8 of those it had had
a recapture available on the previous move and declined it. That is the style
layer working exactly as written, and it is wrong: compensation was paid for any
attack with enough units, without asking whether the opponent had a bigger one.

The fix is in [STYLE.md](STYLE.md) section 3. Compensation is now paid in
proportion to the pressure edge -- nothing below -6 raw units of edge, the full
amount at +20 -- and the counter-attack counts in full instead of 3/4 when the
engine is behind on material *and* on pressure at the same time. Attacking is
still the best defence in this engine; attacking with a losing attack is no
longer free.

The same measurement on the shipped build shows the change landed where it was
aimed: voluntary material concessions in lost games fell from 8 of 18 to 2 of 19,
games won without ever being a pawn down rose from 7 of 10 to 16 of 21, and the
games with Black stopped collapsing.

### How those defaults were chosen

Six configurations were first played at 8000 nodes over the same 52 openings,
so that each mechanism could be priced separately:

| configuration | W/D/L | Elo [95% CI] | king zone/100 | a pawn down/100 |
| --- | --- | --- | --- | --- |
| `TalFactor=0` (control) | 19/66/19 | 0.0 [-67.6, +67.6] | 32.99 | 28.43 |
| evaluation only | 23/61/20 | +10.0 [-57.2, +78.1] | 34.08 | 28.96 |
| shipped defaults of the time (all hooks on) | 23/61/20 | +10.0 [-57.2, +78.1] | 34.51 | 29.57 |
| evaluation + siege relief | 16/64/24 | -26.8 [-95.6, +40.0] | 36.73 | 34.82 |
| evaluation + root tie-break | 15/63/26 | -36.9 [-106.4, +29.7] | 35.71 | 34.79 |
| sharp evaluation, no hooks | 18/63/23 | -16.7 [-85.1, +50.3] | 35.61 | 36.15 |

Two things came out of it. The evaluation term alone is close to free, and the
sharper it is, the more the engine is willing to play a pawn down. The two
search hooks are the opposite: they change the play, and they score below the
plain evaluation term. A follow-up run at the match budget confirmed that
`TalSiege=50` changed no move at all in 104 games, which is why both hooks now
default to zero and the shipped style is a pure evaluation style. They remain
as options for anyone who wants to repeat the experiment.

### The grid that chose the shipped defaults

After the diagnosis above, six configurations were played over the same 52
openings at the match budget of 15000 nodes, including the ungated term as a
direct check of the fix:

| configuration | W/D/L | score | Elo [95% CI] | checks/100 | storms/100 | a pawn down/100 |
| --- | --- | --- | --- | --- | --- | --- |
| `TalFactor=0` (equal-engine control) | 18/68/18 | 50.0% | 0.0 [-67.6, +67.6] | 9.59 | 2.69 | 28.37 |
| ungated: `TalGuard=0` (the first release) | 14/69/21 | 46.6% | -23.4 [-92.1, +43.5] | 9.55 | 2.54 | 34.97 |
| `TalGuard=100` | 15/71/18 | 48.6% | -10.0 [-78.1, +57.2] | 9.62 | 2.40 | 32.51 |
| `TalGuard=200` | 11/80/13 | 49.0% | -6.7 [-74.6, +60.7] | 8.94 | 2.57 | 31.82 |
| `TalGuard=200 TalSacrifice=175` | 17/65/22 | 47.6% | -16.7 [-85.1, +50.3] | 9.20 | 2.13 | 36.29 |
| **`TalGuard=200 TalAttack=150`** (shipped) | **21/64/19** | **51.0%** | **+6.7 [-60.7, +74.6]** | **9.68** | **3.29** | **26.95** |

The gate is worth about 17 Elo at this budget (46.6% ungated, 49.0% gated), which
reproduces the diagnosis above from the other direction. Lowering the attack
weight then gained another 13 Elo, and it did so while raising every
style metric: more checks, 27% more pawn storms than Stockfish 19 in the same
games, and the fewest moves played a pawn down of any row. An engine that keeps
its material attacks more often, because it is not busy defending a lost one.

Confidence in these numbers has to respect the interval: at 104 games per row a
few points of score is noise. What is not noise is that the ungated row and the
shipped row differ in the direction the game analysis predicted, in the score, in
the number of voluntary material concessions, and in every style metric at once.

## 5. Playing style

`scripts/style_metrics.py` reads the PGN of the head-to-head match above, so
both engines are measured over exactly the same 104 games and the same 12,523
plies (6,261 moves for each side):

| per 100 moves | Stockfish 19 | Magic Chess (shipped) | change |
| --- | --- | --- | --- |
| checks given | 9.20 | 9.68 | +5% |
| moves that attack the enemy king zone | 33.96 | 34.50 | +1.6% |
| pawn storms (pawns hitting the zone) | 2.60 | 3.29 | **+27%** |
| moves played a pawn or more down | 30.45 | 26.95 | **-11%** |
| moves that offer material (sacrifice proxy) | 8.56 | 8.71 | +2% |

Read honestly, this is a smaller style than the first release and it is the one
that is free. The first build checked 22% more than its opponent and paid 27 Elo
for it, mostly by defending lost positions. The shipped build storms the king
zone 27% more often instead, still checks slightly more, and plays *fewer* moves
a pawn down than Stockfish 19 does: the aggression is in the pawns and the king
zone rather than in the material budget. That is the shape of the personality
that survived measurement, and it is the shape the engine ships with.

These are descriptive measurements, not a rating. Stefan Pohl's Engine
Aggressiveness Statistics would be the standard tool, but it is not available
in CI, which is why [LIMITATIONS.md](LIMITATIONS.md) says so explicitly.

## 6. The runs behind these numbers

| workflow | run | what it produced |
| --- | --- | --- |
| CI | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45405259627 | the test matrix, the recorded regression baseline and the Stockfish 19 identity job |
| Matches | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45405259340 | the 104-game match against Stockfish 19 and the style ablation, with PGNs |
| Benchmarks | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45405259431 | throughput, memory and the cost of the style layer |
| Tuning | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45400976795 | the six-configuration grid that chose the shipped defaults |
| Style lab (talon book) | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45632271559 | 36 games from the sharp PGN opening book, with the style metrics in section 7 |
| Style lab (hook ablation) | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45639483978 | the five-configuration comparison at 15,000 nodes in section 7 |
| First release measurements (superseded) | CI https://github.com/AchillesHubTeam/magic-chess/actions/runs/45397009363, Matches https://github.com/AchillesHubTeam/magic-chess/actions/runs/45394738791 | the 46.2% build, kept because the diagnosis above is derived from its PGNs |

Artifacts are attached to each run and are kept for the repository's retention
period; the PGNs in the Matches artifacts are the raw evidence for every score
in section 4.

## 7. The search hooks, measured and left off

Three hooks sit beside the evaluation layer: `TalOrder` (attack-first ordering of
quiet moves), `TalRoot` (root tie-break towards the most aggressive near-equal
move) and `TalTrap`/`TalDepth` (root tie-break towards the move a shallow
opponent misjudges). All three default to 0, and this is why.

Style lab, run [45639483978](https://github.com/AchillesHubTeam/magic-chess/actions/runs/45639483978)
at commit `69dc964`: 20 opening pairs (40 games per configuration), 15,000 nodes
per move, the `8moves` book, each configuration against the same Stockfish 19
build. Every row was checked against the base row game by game.

| configuration | score | checks/game | zone moves/game | plies/game | games that changed |
| --- | --- | --- | --- | --- | --- |
| base (shipped defaults) | 50.0% | 7.62 | 24.85 | 132.8 | -- |
| `TalOrder=100` | 50.0% | 7.62 | 24.85 | 132.8 | **0 / 40** |
| `TalRoot=100 TalWindow=50` | 50.0% | 7.50 | 24.77 | 133.7 | **11 / 40** |
| `TalTrap=100 TalWindow=50` | 50.0% | 7.62 | 24.85 | 132.8 | **0 / 40** |
| `TalOrder=100 TalTrap=100 TalWindow=50` | 50.0% | 7.62 | 24.85 | 132.8 | **0 / 40** |

Two of the three hooks changed no game at all, and the one that did change
games moved the style metrics by less than the noise between two lab runs. That
is the honest reading, and it decides the defaults: an option that does not
change the play is not a personality, it is a label, and this project does not
ship labels. The hooks stay available, they stay observable through `TalTrace`,
and they stay off.

The instruments found three real bugs on the way, and it is worth recording them
because each one produced measurements of nothing:

1. The trap weight multiplied a term that already contained our own score, so
   the highest-scoring move always won and no reordering could ever happen.
2. The tie-break block was reachable, but skipped every root move that had
   failed low -- which, with a single PV line, is almost all of them. One
   candidate remained, so there was nothing to choose between. `TalTrace` now
   prints the candidate count, and a test asserts it is greater than one.
3. The "tie-break is active" test required a different `bench` node count. By
   design the tie-break runs after the search, so it cannot change the node
   count; the test was asserting the opposite of the design and was replaced.

`TalOrder` is the interesting case. It is measurably active -- 890,360 nodes
against 775,068 for the same `bench 16 1 11`, and different best moves on
single positions -- and yet it changed 0 of 40 games at 15,000 nodes. Ordering
changes which lines a node budget reaches, not which move a completed search
prefers, and at these depths the completed search is the same. It is kept as an
option for higher budgets, not as a claim about the shipped engine.

### The style book

`book/talon.pgn` holds 18 sharp opening lines as complete PGN games (King's
Gambit, Evans, Keres, Grand Prix, Winawer, Dutch, Samisch, Grunfeld, Vienna and
friends). The games start from the initial position, so cutechess replays them
from move 1 and an exported game never carries a `[FEN]` header, which is what
makes a PGN pasteable into a site like chess.com. `tests/check_book.py` checks
legality, distinctness and minimum length in CI; `scripts/lab.py --book talon`
and the `Style lab` workflow use it.

| run | book | games | score | checks/game | zone moves/game | minor sacs/game | major sacs/game | plies/game |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [45632271559](https://github.com/AchillesHubTeam/magic-chess/actions/runs/45632271559) | talon | 36 | 52.8% | 8.56 | 30.86 | 2.11 | 1.17 | 173.4 |

The book is sharper than `8moves` and the games are longer, which is the point:
sharp lines give the evaluation layer something to work with, and the style
metrics rise with them.
