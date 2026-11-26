# Testing

Magic Chess is tested through its UCI interface only. Nothing is linked
against the engine's internals, so the tests exercise exactly the binary a
user runs, on Linux and on Windows.

## The harness

```sh
python3 tests/run_tests.py --engine src/magic-chess \
    --net src/nn-1a298aa575a0.nnue --mates tests/mates.epd --slow
```

| flag | meaning |
| --- | --- |
| `--engine PATH` | binary to test |
| `--net PATH` | the verified network file, for the embedding tests |
| `--mates PATH` | an EPD file of mate problems (`FEN ; <moves>` form) |
| `--regression PATH` | regression record to compare against |
| `--update-regression` | overwrite the record (CI does this when it is absent) |
| `--slow` | also run the deepest perft cases |
| `--json-out PATH` | write machine-readable results |

Exit status is 0 only if every test passes. The harness prints one line per
test with `PASS`/`FAIL`, the observed value, and the expected value, which makes
a CI failure readable without opening a log archive.

## What is checked

| test | what it proves |
| --- | --- |
| `uci/id-name` | the engine identifies itself as Magic Chess |
| `uci/id-author` | the Stockfish attribution is present |
| `uci/options` | all standard options exist, plus the six `Tal*` options |
| `uci/options-count` | the option map is populated |
| `nnue/loaded` | a network is loaded and reported on `isready` |
| `nnue/expected-net` | the report names `nn-1a298aa575a0.nnue` |
| `nnue/eval-runs` | `eval` returns an NNUE evaluation, not a classical one |
| `magic/eval-trace` | the style term appears in `eval` trace output |
| `nnue/external-load` | the same network can be loaded from a file with `EvalFile` |
| `nnue/embedded-in-binary` | the network bytes really are inside the executable |
| `perft/<pos>/<depth>` | move generation: 6 positions, depths 1-4 (5 for some), exact counts |
| `search/depth` | a search returns a legal move in UCI long algebraic form |
| `search/info` | the search emits score information |
| `search/finds-mate-in-1` | the engine finds an immediate mate (`f3f7`) |
| `search/multithreaded` | a 4-thread search returns a legal move |
| `bench/deterministic` | two bench runs give identical node counts |
| `bench/nodes` | the bench actually searches |
| `bench/tal-zero-differs` | the style layer changes search with `TalFactor=100` but not with `TalFactor=0` |
| `mate/<n>` | every position in the mate suite is solved to the right mate distance |
| `regression/stable` | fixed-depth scores and best moves match the recorded baseline |

Perft counts for the five published positions are the standard published
values (start position, "Kiwipete", positions 3, 4 and 5). The sixth position
is not one of those: its counts were produced by an independent implementation
(python-chess) and are used as a move-generation oracle, so the engine is never
graded against its own output.

## The mate suite

`tests/mates.epd` contains mate-in-one positions in EPD form:

```
6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1 ; 1
```

The harness plays `go mates <n>` and checks that the engine announces
`score mate n` and returns a move that achieves it.

## The regression suite

`tests/regression.json` records, for a fixed set of positions, the depth, the
best move and the score. The record is generated once on a known-good build,
committed, and compared strictly afterwards. A change that alters the search
result at fixed depth on a quiet position is a change that must be justified.

```sh
python3 tests/run_tests.py --engine src/magic-chess \
    --regression tests/regression.json --slow          # compare
python3 tests/run_tests.py --engine src/magic-chess \
    --regression tests/regression.json --update-regression   # re-record
```

## CI

`.github/workflows/ci.yml` runs on every push and pull request:

| job | what it does |
| --- | --- |
| `linux` (3 variants) | fetches and verifies the network, builds with GCC (AVX2 and SSE4.1+POPCNT) and Clang (AVX2), runs the full suite, runs `bench`, uploads the binary, the bench log and the test results |
| `windows-x86-64-avx2` | cross-compiles a static `magic-chess.exe` on Linux |
| `windows-test` | runs the full suite on a real `windows-latest` runner against that artifact |
| `stockfish-19-identity` | builds upstream Stockfish at `sf_19` and this engine, and asserts that `TalFactor=0` produces the identical bench node count, while the default produces a different one |

The identity job is the strongest statement in the repository: it is a
mechanical proof that the style layer is the only difference from Stockfish 19
and that it can be switched off completely.

## Elo testing

See [ELO_TESTING.md](ELO_TESTING.md).
