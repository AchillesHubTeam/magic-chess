# Building

## Requirements

* a C++17 compiler (GCC 11+, Clang 14+, or MinGW-w64 on Windows),
* GNU make,
* Python 3.8+ (only to fetch and verify the network),
* about 2 GiB of disk space and 1 GiB of RAM per compiler process.

## Get the network

The network is not stored in this repository (it is 93.9 MiB). Fetch and
verify it first:

```sh
python3 scripts/fetch_nnue.py
```

This downloads `nn-1a298aa575a0.nnue`, checks its size and SHA-256 against the
pinned values in the script, and writes it to `src/`. Details:
[NNUE.md](NNUE.md).

## Linux

```sh
cd src
make -j build ARCH=x86-64-avx2        # or any architecture from the table
```

The binary is `src/magic-chess`.

For a release-quality build, use profile-guided optimisation:

```sh
make -j profile-build ARCH=x86-64-avx2
```

## Windows

### Native (MSYS2 / MinGW-w64)

```sh
cd src
make -j build ARCH=x86-64-avx2 COMP=mingw
```

### Cross-compilation from Linux

```sh
sudo apt-get install -y g++-mingw-w64-x86-64
cd src
make -j build ARCH=x86-64-avx2 COMP=mingw
```

This produces `src/magic-chess.exe`, statically linked against the MinGW
runtime. This is exactly how the released Windows binary and the CI
`windows-x86-64-avx2` artifact are produced, and the result is then tested
natively on a Windows runner.

## Architectures

| `ARCH` | instruction set | notes |
| --- | --- | --- |
| `x86-64-avx2` | AVX2 + BMI2 | default for the releases here; needs Haswell or newer |
| `x86-64-sse41-popcnt` | SSE4.1 + POPCNT | wider hardware compatibility |
| `x86-64` | baseline x86-64 | slowest, runs anywhere |
| `x86-64-bmi2` | BMI2 | older BMI2 targets |
| `x86-64-avx512` | AVX-512 | newest Intel/AMD |
| `armv8` | AArch64 | ARM servers, Apple silicon via emulation |
| `apple-silicon` | AArch64 + NEON | macOS on Apple silicon |

`make help` lists every target supported by this tree.

## Universal binary

```sh
make -j build ARCH=x86-64-avx2 COMP=gcc universal
```

builds a single executable containing several instruction-set variants and
dispatches at run time. Magic Chess needs no changes for this: the style layer
is compiled per variant like every other translation unit, and the embedded
network is shared.

## Build variants

| target | what it does |
| --- | --- |
| `make build` | normal optimised build |
| `make debug` | assertions and debug symbols |
| `make profile-build` | PGO build, best speed |
| `make sanitize` | address/undefined-behaviour sanitizers |
| `make clean` | remove objects and the executable |

## Threads

There is one binary per architecture: single-threaded and multi-threaded play
are the same executable, selected at run time with the standard UCI option
`Threads`. The default is 1.

```
setoption name Threads value 8
setoption name Hash value 512
```

## Verifying a build

```sh
cd src
./magic-chess bench 16 1 13        # must print "Nodes searched  : <n>"
cd ..
python3 tests/run_tests.py --engine src/magic-chess \
    --net src/nn-1a298aa575a0.nnue --mates tests/mates.epd --slow
```

See [TESTING.md](TESTING.md).
