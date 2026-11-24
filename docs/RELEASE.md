# Releasing

A release is produced entirely by GitHub Actions. Nothing is built by hand, so
a published binary is exactly the binary that passed the tests in the same
workflow run.

## What a release contains

| asset | what it is |
| --- | --- |
| `magic-chess-x86-64-avx2-linux.tar.gz` | profile-guided Linux build, AVX2 |
| `magic-chess-x86-64-sse41-popcnt-linux.tar.gz` | profile-guided Linux build, SSE4.1+POPCNT |
| `magic-chess-x86-64-avx2-windows.zip` | MinGW cross build, 64-bit PE |
| `*.sha256`, `SHA256SUMS.txt` | SHA-256 of every archive |

Each archive holds the executable, `Copying.txt`, `AUTHORS`, `README.md`,
`docs/` and `licenses/`, and the JSON test report produced when that very
executable was tested. The NNUE network is compiled into the executable, so
there is no second file to download.

## Cutting a release

1. Make sure `main` is green: the `CI` workflow (three Linux builds, a Windows
   cross build, a native Windows test and the Stockfish 19 identity check) and
   the `Benchmarks` workflow must have passed on that commit.
2. Tag it and push the tag:

```sh
git tag -a v1.0.0 -m "Magic Chess 1.0.0"
git push origin v1.0.0
```

3. The `Release` workflow builds with `profile-build`, runs the full test suite
   against each release binary, packages it, verifies the Windows executable is
   a standalone 64-bit PE, tests it natively on a Windows runner, and only then
   creates the GitHub release with the archives and checksums attached.

If a step fails, no release is created, because publication depends on every
earlier job succeeding.

## Re-running

The workflow can be started by hand from the Actions tab with the tag to
create. Publication is idempotent: an existing release is reused and its assets
are replaced.

## Version string

`uci` reports `id name Magic Chess 1.0-YYYYMMDD[-m]-<sha>`, where the date and
the short commit are baked in at build time by `src/Makefile`, and the `-m`
marks a modified working tree. A released binary therefore always says exactly
which source it came from:

```
id name Magic Chess 1.0-20261124-5280315
```

`id author` names both this project and the Stockfish developers, as the GPL
requires.
