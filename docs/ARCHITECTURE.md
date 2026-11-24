# Architecture

Magic Chess is Stockfish 19 with a style layer, not a rewrite. This document
explains the layout, the three points where the style layer touches the search,
and the invariants that keep the engine honest.

## Layout

```
src/                the engine; identical to upstream Stockfish 19 except for
                    the files listed in licenses/UPSTREAM.md
src/magic/tal.h     the style layer interface
src/magic/tal.cpp   the style layer implementation
src/nnue/           Stockfish 19 NNUE inference, feature sets, embedding
src/syzygy/         Stockfish 19 tablebase probing
tests/              UCI test harness, perft and mate suites, regression data
scripts/            network fetch/verify, UCI driver, match runner, metrics
docs/               this documentation
```

Everything in `src/` keeps Stockfish's flat layout and `VPATH` build, so
`make` behaves exactly as upstream and every architecture target still works.

## The base

`src/` is upstream Stockfish at tag `sf_19`, commit
`edb0d9db6731067ec50ce619ff372b463bc4dd5d`. The inherited code keeps its
original `namespace Stockfish` and its original file names. That is a
deliberate decision:

* the universal-binary build passes `-DStockfish=<arch>` to compile the same
  translation units into per-architecture namespaces
  (`src/entry_x86.cpp`), so renaming the namespace would break that machinery;
* keeping the upstream namespace makes diffs against Stockfish 19 readable and
  makes it obvious which code is inherited and which is new;
* all new code lives in its own `namespace MagicChess`, so there is no
  ambiguity about origin.

`src/magic/tal.cpp` therefore starts with `using namespace Stockfish;` and
`using namespace Stockfish::Attacks;` so it can use `Position`, `Bitboard`,
`attacks_bb` and friends without prefixing every name.

## The three integration points

### 1. Evaluation — `src/evaluate.cpp:67`

```cpp
v += MagicChess::eval_bonus(pos);
```

This happens after the NNUE evaluation (and Stockfish's own optimism blend)
and before the fifty-move-rule damping, so the style bonus is subject to the
same endgame scaling as everything else. `Eval::trace` prints the term as
`Tal style term`, which is what the test suite looks for when it checks that
the layer is alive.

`eval_bonus` returns exactly `VALUE_ZERO` when `TalFactor` is 0, so the
evaluation reduces to Stockfish 19's own. The `stockfish-19-identity` job
checks the consequence that is observable from outside: the same bench node
count as a from-source build of upstream `sf_19`.

### 2. Late-move reductions — `src/search.cpp:802` and `:1384` (off by default)

When a node is entered, the engine records whether the side to move is running
a siege (two or more attackers of the enemy king, or one attacker plus the
queen). In the reduction step,

```cpp
if (ss->talSiege && !capture && !givesCheck)
    r -= 720 * MagicChess::knobs().siege * MagicChess::knobs().factor / 10000;
```

i.e. about 0.7 plies less reduction at `TalSiege=100`. Attacking moves are
searched deeper, which is where a sacrifice is proven or refuted. The term is
multiplied by `TalFactor`, so it vanishes when the layer is disabled.

`TalSiege` defaults to 0, because the hook changed no move in 104 measured
games while adding per-node work. Setting it above 0 re-enables it.

### 3. Root tie-break — `src/search.cpp:632` (off by default)

After the iterative deepening loop finishes, the engine may reorder the root
move list. A move is eligible only if it is within `TalWindow` centipawns of
the best score, the search is not multi-PV, and the best score is neither
decisive nor tablebase-derived. Among eligible moves, the one with the highest
post-move attacking score is rotated to the front.

This can only choose among moves the search already rates as equal, which is
why it was expected to change the *character* of play without weakening the
*result* of the search. Measurement disagreed: the configuration that used it
scored below the plain evaluation term, so `TalRoot` defaults to 0.

### 4. Option plumbing — `src/engine.cpp:145`

```cpp
MagicChess::register_options(options);
MagicChess::refresh(options);
```

The six `Tal*` options are registered with the engine's option map. Every
change callback re-reads all of them into a process-wide knob struct, so a UCI
`setoption` takes effect immediately and is visible to every thread.

## Cost

`eval_bonus` performs two bitboard passes (one per side) over at most sixteen
pieces, sharing a single occupancy computation. It allocates nothing and calls
no NNUE code. The cost is therefore a small constant per evaluation; the search
changes cost nothing at all. The measured node-rate impact is reported with the
benchmark results rather than asserted here.

## Determinism

The style layer is a pure function of the position and the knob values. It has
no randomness, no timing dependence and no thread-local state, so:

* the same binary produces the same bench node count on every run
  (`bench/deterministic` in the test suite),
* `TalFactor=0` reproduces Stockfish 19 node counts exactly, which CI verifies
  against a build of upstream `sf_19` (the `stockfish-19-identity` job),
* matches at a fixed node budget are reproducible.

## Threading

The knobs are read-only after `setoption` and are read by all threads. Options
are only changed while the search is idle, which is how the UCI protocol
requires `setoption` to be used. No new locks, atomics or shared mutable state
were introduced.
