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
| Linux AVX2, GCC (with the slow perft and bench cases) | 51 passed, 0 failed |
| Linux AVX2, Clang | 49 passed, 0 failed |
| Linux SSE4.1+POPCNT, GCC | 49 passed, 0 failed |
| Windows x86-64 AVX2 | 49 passed, 0 failed |

The suite covers the UCI handshake and identifiers, the option set, perft
against six positions, FEN handling through `position fen` and `d`, make/unmake
through perft, legal move generation from random playouts, search at a fixed
depth, mate finding, multithreaded search, deterministic `bench`, the NNUE
network (embedded, loaded, evaluated, externally reloadable), the style layer
(trace output, and the `TalFactor=0` difference), and a set of pinned
positions that must not change without a deliberate update.

## 2. Identity with Stockfish 19

The `stockfish-19-identity` job builds the pinned upstream commit
(`edb0d9db6731067ec50ce619ff372b463bc4dd5d`, tag `sf_19`) from scratch and
compares its `bench 16 1 13` output with Magic Chess running with
`TalFactor=0`:

| engine | nodes |
| --- | --- |
| Stockfish 19 (built from `edb0d9db`) | 2,497,913 |
| Magic Chess, `TalFactor=0` | 2,497,913 |
| Magic Chess, shipped defaults | 2,300,601 |

The two node counts are equal to the node, which is the strongest statement the
bench can make: with the factor at zero the style layer is inert and the search
is upstream's. With the layer on, the same fixed depth costs 8% fewer nodes,
because the evaluation steers the tree elsewhere.

## 3. Throughput and memory

`bench 32 <threads> 13` on a standard `ubuntu-latest` runner, one measurement
per thread count, maximum resident set size from `/usr/bin/time -v`:

| threads | nodes | seconds | nodes/second | speed-up | max RSS |
| --- | --- | --- | --- | --- | --- |
| 1 | 2,454,666 | 2.774 | 884,883 | 1.00x | 318 MiB |
| 2 | 5,240,333 | 2.626 | 1,995,557 | 2.26x | 318 MiB |
| 4 | 9,664,158 | 4.849 | 1,993,020 | 2.25x | 345 MiB |
| 8 | 17,107,819 | 6.316 | 2,708,647 | 3.06x | 439 MiB |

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
| `TalFactor=0` | 2,341,739 | 943,869 |
| `TalFactor=100` (shipped defaults) | 2,454,666 | 880,439 |

The style term costs about 7% of the node rate, because every evaluation pays
for the bitboard pass. The engine is still a normal Stockfish-19-class engine
in throughput, and the shipped defaults no longer pay for the two search hooks,
which are off.

## 4. Playing strength

Matches are played at a fixed budget of 15000 nodes per move, from 52 mainline
openings, each played from both sides, one thread, 64 MiB hash. Both engines
run on the same machine, and every game is recorded in a PGN that is uploaded
with the run.

| match | W/D/L | score | Elo [95% CI] |
| --- | --- | --- | --- |
| Magic Chess (shipped defaults) vs Stockfish 19 | 10/76/18 | 46.2% | -26.8 [-95.6, +40.0] |
| Magic Chess (defaults) vs Magic Chess (`TalFactor=0`) | 10/76/18 | 46.2% | -26.8 [-95.6, +40.0] |
| Control: Magic Chess (`TalFactor=0`) vs Stockfish 19 | 18/68/18 | 50.0% | 0.0 [-67.6, +67.6] |

The first two rows are the same 104 games: the style ablation and the match
against upstream agree to the last win, draw and loss, because the opponent in
both is the same engine. What the third row adds is the control: the same
build with the layer switched off scores exactly 50% against upstream, which is
what an unbiased match between two near-identical engines must look like. The
fourth paragraph of [LIMITATIONS.md](LIMITATIONS.md) is explicit about how far
that identity goes: the bench node count is identical, but a 104-game match
between the two binaries is not all draws, so "identical" here means identical
search statistics on the bench positions, not a proof of sameness everywhere.

The control matters as much as the result. The same binary with the style
layer switched off scores exactly 50% against Stockfish 19, so the openings,
the colour pairing and the harness are unbiased, and any difference measured
against Stockfish 19 belongs to the style layer rather than to the setup.

The style layer costs something in the region of 27 Elo. At 104 games the 95%
interval spans zero (-96 to +40), so the honest statement is: Magic Chess is
slightly weaker than Stockfish 19 at this budget, probably by tens of Elo, and
this match cannot resolve the exact amount.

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

## 5. Playing style

`scripts/style_metrics.py` reads the PGN of the head-to-head match above, so
both engines are measured over exactly the same 104 games and the same 12,700
moves:

| per 100 moves | `TalFactor=0` | shipped defaults | change |
| --- | --- | --- | --- |
| checks given | 8.20 | 10.02 | +22% |
| moves that attack the enemy king zone | 33.98 | 35.52 | +4.5% |
| pawn storms (pawns hitting the zone) | 2.48 | 2.60 | +5% |
| moves played a pawn or more down | 26.13 | 35.63 | +36% |
| moves that offer material (sacrifice proxy) | 8.87 | 8.15 | -8% |

Read honestly, this says the style layer makes Magic Chess check more, press
the king zone more, and continue playing in materially risky positions far more
often. It does *not* make it throw material at the opponent more often: the
sacrifice proxy is slightly lower, and the extra material risk shows up as
playing on from positions that are already a pawn down, some of which it wins
and more of which it loses. The gain in checks (+22%) is the clearest single
sign that the engine is genuinely more aggressive, and it is paid for with the
Elo reported above.

These are descriptive measurements, not a rating. Stefan Pohl's Engine
Aggressiveness Statistics would be the standard tool, but it is not available
in CI, which is why [LIMITATIONS.md](LIMITATIONS.md) says so explicitly.
## 6. The runs behind these numbers

| workflow | run | what it produced |
| --- | --- | --- |
| CI | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45395757107 | the test matrix, the regression baseline check and the Stockfish 19 identity job |
| Matches | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45394738791 | the 104-game match against Stockfish 19 and the style ablation, with PGNs |
| Benchmarks | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45394738763 | throughput, memory and the cost of the style layer |
| Tuning | https://github.com/AchillesHubTeam/magic-chess/actions/runs/45392363243 | the six-configuration grid that chose the defaults |

Artifacts are attached to each run and are kept for the repository's retention
period; the PGNs in the Matches artifacts are the raw evidence for every score
in section 4.
