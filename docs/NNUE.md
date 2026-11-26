# The neural network: provenance and verification

Magic Chess uses **exactly one** neural network: the one that ships with
Stockfish 19. No other network is bundled, downloaded, substituted or
condoned, and the hand-crafted evaluation has not been re-enabled.

## Identity

| property | value |
| --- | --- |
| file name | `nn-1a298aa575a0.nnue` |
| size | `98,511,183` bytes (93.9 MiB) |
| SHA-256 | `1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2` |
| primary source | `https://tests.stockfishchess.org/api/nn/nn-1a298aa575a0.nnue` |
| mirror | `https://github.com/official-stockfish/networks/raw/master/nn-1a298aa575a0.nnue` |
| declared by | `src/evaluate.h:36` (`#define EvalFileDefaultName "nn-1a298aa575a0.nnue"`) |

The file name is not arbitrary: Stockfish names its networks after the first
twelve hex digits of their SHA-256. The full hash above was computed on the
downloaded file and matches that prefix, which is Stockfish's own integrity
convention.

## Provenance chain

1. **The engine source is Stockfish 19.** `src/` is a copy of upstream
   Stockfish at tag `sf_19`, commit
   `edb0d9db6731067ec50ce619ff372b463bc4dd5d`, with the changes listed in
   [../licenses/UPSTREAM.md](../licenses/UPSTREAM.md).
2. **That source declares this network.** `EvalFileDefaultName` in
   `src/evaluate.h` names `nn-1a298aa575a0.nnue`. Nothing in the tree changes
   that name.
3. **The archive is checked before every build.** `scripts/fetch_nnue.py`
   downloads the file, checks its exact size and its SHA-256 against the
   pinned digest above, and only then writes it to
   `src/nn-1a298aa575a0.nnue`. `.github/workflows/ci.yml` runs that script as a
   required step in every build job, so a build can never see a different
   network.
4. **The archive is compiled into the binary.** `src/nnue/network.cpp:50` uses
   `INCBIN(EmbeddedNNUE, EvalFileDefaultName)`, i.e. the bytes of that file are
   embedded at build time (the universal-binary path in
   `src/nnue/nnue_embed.cpp` does the same with `#embed`).
5. **The running engine reports the network it loaded.** On `isready` the
   engine prints, for example,
   `info string NNUE evaluation using nn-1a298aa575a0.nnue (94MiB, (...))`.
6. **The test suite checks all of this.** `tests/run_tests.py` asserts that the
   start-up report names the expected network, that an external copy of the
   same file can be loaded through the `EvalFile` option, that `eval` produces
   an NNUE evaluation, and that the first 32 bytes of the network file appear
   verbatim inside the built executable.

## Architecture

The network is a Stockfish 19 feature-transformer network with 8 layer stacks
(`src/nnue/nnue_architecture.h`):

| component | value |
| --- | --- |
| input features | `HalfKAv2_hm` + `FullThreats` + `PP_3Wide` |
| input dimensions | 86896 |
| first hidden layer | 1024 (`L1`) |
| second hidden layer | 32 (`L2`) |
| third hidden layer | 32 (`L3`) |
| final layer | 1 |
| layer stacks | 8 |
| PSQT buckets | 8 |

At run time the engine prints exactly what it loaded. The observed line,
identical on Linux and Windows and under GCC and Clang, is:

```
info string NNUE evaluation using nn-1a298aa575a0.nnue (109MiB, (86896, 1024, 32, 32, 1))
```

The tuple is `(input dimensions, first hidden layer, second, third, output)`.
The `109MiB` figure is the size of the network in memory (padded weights), not
the size of the file, which is 93.9 MiB.

## Why the network is not in the repository

It is 93.9 MiB, which is close to GitHub's 100 MiB hard limit for a single
file and would make every clone and every CI checkout needlessly heavy.
Instead:

* the repository contains the pinned URL, size and SHA-256,
* every build fetches and verifies the file,
* each binary embeds the network, so a downloaded release is self-contained
  and needs no external file; the release notes record the pinned SHA-256 so a
  user can re-verify the network independently.

`scripts/fetch_nnue.py --check` verifies an existing copy without downloading
anything.
