# Magic Chess

Magic Chess is a free, open-source UCI chess engine with a deliberately
**attacking, sacrificial playing style**, built on the Stockfish 19 foundation.

It is a complete engine, not a wrapper: it has its own search and evaluation
changes, its own build, its own test suite and its own release artifacts. It is
CPU-only, runs on Linux and Windows, supports NNUE and multiple threads, and
uses exactly the official Stockfish 19 neural network
(`nn-1a298aa575a0.nnue`), verified by SHA-256 before every build.

```
$ ./magic-chess
Magic Chess 1.0-20261124-9b03998
id name Magic Chess 1.0-20261124-9b03998
id author the Magic Chess developers, based on Stockfish 19 by the Stockfish developers
```

## What Magic Chess is

* **A real engine.** Full UCI, NNUE evaluation, alpha-beta search with all of
  Stockfish 19's pruning and reduction machinery, Syzygy tablebase support,
  multi-threaded search, Linux and Windows binaries.
* **A stylistic engine.** A bounded "Talon" layer rewards attacking potential
  in the evaluation and pays part of a material deficit back when the attack
  is real. The result is an engine that plays on with a pawn or two less when
  the initiative justifies it, and defends properly when it does not. The
  style lives entirely in the evaluation: two search hooks exist but are off
  by default, because they measured worse than they looked (see
  [docs/RESULTS.md](docs/RESULTS.md)).
* **Auditable.** With `TalFactor=0` the style layer is inert, and the engine
  reproduces Stockfish 19's bench node count exactly (2,497,913 on the
  standard bench). CI proves it every run by building upstream Stockfish at
  tag `sf_19` from source and comparing the two.

## What Magic Chess is not

* It is **not** a random-sacrifice engine. Every style term is bounded,
  scaled by material, and subtracted when the opponent has the stronger
  attack.
* It is **not** a Stockfish wrapper or a book. There is no opening book, no
  tablebase cheating, and no move selection borrowed from another engine.
* It is **not** claimed to be stronger than Stockfish 19. The goal is a
  distinct, intelligent attacking style at a cost in Elo small enough that 104
  games cannot resolve it (51.0%, +6.7 [-60.7, +74.6]).

## The style in one page

For each side the engine computes a cheap, bitboard-based *attacking
potential*: which squares of the enemy king zone the side's pawns, knights,
bishops, rooks and queen cover, which pieces attack the king square directly,
whether lines through the king are open, and how many flight squares the king
has left. That raw signal passes through a super-linear curve, so a small
attack is nearly free and a serious attack is worth a lot. The term is then

* **bounded** to `[-180, +220]` centipawns,
* **symmetrised** — the opponent's attack is subtracted, so the engine
  defends as willingly as it attacks,
* **compensated** — part of a material deficit (at most half) can be paid for
  by attacking potential, never more,
* **optional** — seven UCI options, all defaulting to the tuned values.

Compensation is only paid for an attack that is stronger than the opponent's
counter-attack: attacking is the best defence in this engine, but it is never
an excuse to throw material at a dead attack.

Three places in the search know about it: the evaluation (the term above),
late-move reductions (a siege in progress is searched deeper), and the choice
among near-equal root moves (ties break toward the attack).

See [docs/STYLE.md](docs/STYLE.md) for the exact formulas and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how it is wired into
Stockfish 19's search.

## UCI options

| Option | Default | Range | Meaning |
| --- | --- | --- | --- |
| `TalFactor` | 100 | 0-200 | Master gain of the style layer. `0` disables it completely. |
| `TalAttack` | 150 | 0-200 | Weight of the attacking-potential term. |
| `TalSacrifice` | 150 | 0-200 | Weight of the material-compensation term. |
| `TalSiege` | 0 | 0-200 | Relief of late-move reductions in a siege. Off: measured lift, no measured benefit. |
| `TalRoot` | 0 | 0-200 | Reordering of near-equal root moves toward the attack. Off, for the same reason. |
| `TalWindow` | 12 | 0-50 | Root reordering window in centipawns, if `TalRoot` is on. |
| `TalGuard` | 200 | 0-200 | How strictly compensation demands a real pressure edge over the opponent. `0` restores the ungated term. |

All normal Stockfish 19 options (`Threads`, `Hash`, `MultiPV`, `EvalFile`,
`Skill Level`, `UCI_Chess960`, `SyzygyPath`, ...) are present and unchanged.

## Building

```sh
cd src
python3 ../scripts/fetch_nnue.py     # downloads and verifies the SF19 network
make -j build ARCH=x86-64-avx2       # Linux
make -j build ARCH=x86-64-avx2 COMP=mingw   # Windows cross-build
```

The executable is `src/magic-chess` (`src/magic-chess.exe` on Windows).
See [docs/BUILD.md](docs/BUILD.md) for every architecture and toolchain.

## Verification

Everything in this repository is verified by GitHub Actions on public
runners; nothing is compiled or benchmarked on the machine that edited the
sources. The workflows check, among other things:

* the network's size and SHA-256, and that the network is embedded in the
  produced binary,
* perft 1-5 on the standard positions, exactly matching published counts,
* UCI handshake, option list, search, and multi-threaded search,
* bench determinism, and `TalFactor=0` reproducing Stockfish 19 node counts,
* a mate suite, a fixed-depth regression suite,
* Elo matches against Stockfish 19 with PGNs, logs and a measured style
  comparison.

See [docs/TESTING.md](docs/TESTING.md) and
[docs/ELO_TESTING.md](docs/ELO_TESTING.md).

If you would rather check the Elo claim yourself than read it here, run
[notebooks/kaggle-benchmark.ipynb](notebooks/kaggle-benchmark.ipynb) on Kaggle:
it downloads the release, builds Stockfish 19 from upstream source next to it,
referees the match with cutechess-cli, and writes the PGN and the report.
[notebooks/README.md](notebooks/README.md) explains what it proves.

## Repository layout

```
src/            the engine (Stockfish 19 layout, plus src/magic/)
src/magic/      the Tal style layer: tal.h, tal.cpp
tests/          UCI test harness, perft and mate suites, regression data
scripts/        network fetch/verify, match runner, style metrics, UCI driver
notebooks/      the Kaggle benchmark notebook and the mcbench.py module behind it
docs/           architecture, style, build, testing, provenance, research
.github/        the CI and match workflows
```

## License and attribution

Magic Chess is a derivative work of Stockfish 19 and is distributed under the
**GNU General Public License v3.0**. See [Copying.txt](Copying.txt) for the
license text, [AUTHORS](AUTHORS) for the Stockfish authors, and
[licenses/UPSTREAM.md](licenses/UPSTREAM.md) for the exact upstream commit and
the list of changes. The neural network's provenance is documented in
[docs/NNUE.md](docs/NNUE.md).
