# Upstream: Stockfish 19

Magic Chess is a derivative work of Stockfish and is distributed under the
**GNU General Public License, version 3** (see [../Copying.txt](../Copying.txt)).

| | |
| --- | --- |
| upstream project | <https://github.com/official-stockfish/Stockfish> |
| upstream tag | `sf_19` |
| upstream commit | `edb0d9db6731067ec50ce619ff372b463bc4dd5d` |
| upstream authors | see [../AUTHORS](../AUTHORS) |
| license | GPL-3.0 |

CI rebuilds that exact commit in the `stockfish-19-identity` job, so the
comparison is against the same code the repository was forked from, not against
"some Stockfish".

## What was changed

The fork touches **seven existing files and adds two**, all under `src/`.
Everything else in `src/` is byte-identical to upstream.

| file | added | removed | what changed |
| --- | --- | --- | --- |
| `src/magic/tal.h` | new | — | the style-layer interface: knobs, `Pressure`, `eval_bonus`, `siege`, `move_style` |
| `src/magic/tal.cpp` | new | — | the style-layer implementation |
| `src/evaluate.cpp` | 10 | 0 | includes `magic/tal.h`, adds the style term to the evaluation, prints it in `Eval::trace` |
| `src/search.cpp` | 44 | 0 | records the siege flag per node, relieves LMR in a siege, breaks near-equal root ties toward the attack |
| `src/search.h` | 1 | 0 | one `bool talSiege` member in `Stack` |
| `src/engine.cpp` | 7 | 0 | registers the six `Tal*` UCI options and reads them at start-up |
| `src/makefile`/`Makefile` | 10 | 8 | binary name `magic-chess`, adds `magic/tal.cpp` to the sources and `magic` to `VPATH`, cleans the new objects |
| `src/misc.cpp` | 10 | 12 | version string, engine name/author, and a build identifier that includes the git hash |
| `src/uci.cpp` | 6 | 4 | rebranded help text, documents the `Tal*` options |

Outside `src/`: `README.md`, `CITATION.cff` and `CONTRIBUTING.md` were rewritten
for this project, and `docs/`, `tests/`, `scripts/` and `.github/` were added.
No upstream test, build script or documentation file was silently modified.

## What was not changed

* The NNUE code (`src/nnue/`), including which network is embedded and how it
  is loaded, is untouched. The network itself is the official Stockfish 19
  network; see [../docs/NNUE.md](../docs/NNUE.md).
* The tablebase code (`src/syzygy/`) is untouched.
* The search algorithm, pruning rules, time management, thread pool and
  evaluation structure are untouched except for the three hook points listed
  above, each of which is inert when `TalFactor` is 0.
* The `namespace Stockfish` was kept everywhere, so the universal-binary
  build (`-DStockfish=<arch>`) and any diff against upstream remain valid.

## GPL-3.0 compliance

* The full license text is in [../Copying.txt](../Copying.txt).
* The upstream authors are credited in [../AUTHORS](../AUTHORS) and in the UCI
  `id author` string.
* The source of this fork is published in the same repository that ships the
  binaries, which satisfies the GPL's source-availability requirement.
* Each release artifact ships with the license text and the network's
  provenance; see [../docs/NNUE.md](../docs/NNUE.md).
