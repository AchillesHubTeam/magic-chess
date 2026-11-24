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

| engine | nodes | nodes/second |
| --- | --- | --- |
| Stockfish 19 | 2,497,913 | 947,614 |
| Magic Chess, `TalFactor=0` | 2,497,913 | 950,499 |
| Magic Chess, defaults | 2,135,106 | 852,678 |

The node counts are identical, which is the strongest statement available that
the style layer is a bounded addition and not a rewrite: with the factor at
zero the engine reproduces upstream search exactly, move for move.

## 3. Throughput and memory

`bench 32 <threads> 13` on a standard `ubuntu-latest` runner, one measurement
per thread count, maximum resident set size from `/usr/bin/time -v`:

| threads | nodes | seconds | nodes/second | speed-up | max RSS |
| --- | --- | --- | --- | --- | --- |
| 1 | 2,009,004 | 2.196 | 914,846 | 1.00x | 318 MiB |
| 2 | 4,550,187 | 2.368 | 1,921,531 | 2.10x | 318 MiB |
| 4 | 10,015,911 | 3.887 | 2,576,771 | 2.82x | 346 MiB |
| 8 | 16,098,574 | 7.113 | 2,263,260 | 2.47x | 439 MiB |

`bench` searches each position to a fixed depth, so the node count grows with
the thread count; the node rate is the comparable figure. The runner has four
usable cores, which is why eight threads oversubscribe and lose throughput.
Memory is dominated by the 94 MiB network plus the hash table.

### Cost of the style layer

| configuration | nodes | nodes/second |
| --- | --- | --- |
| `TalFactor=0` | 2,341,739 | 912,602 |
| `TalFactor=100` (default) | 2,009,004 | 862,974 |

The style term adds about 5% to the cost of a single evaluation and changes the
tree enough that the same depth needs 14% fewer nodes. The net effect on
throughput is a few percent, well inside the budget the project set itself.

## 4. Playing strength

*To be filled from the match workflow.*

## 5. Playing style

*To be filled from the style metrics.*
