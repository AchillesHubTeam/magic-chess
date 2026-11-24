# Notebooks

## `kaggle-benchmark.ipynb`

An independent benchmark of the released Magic Chess against Stockfish 19,
suitable for Kaggle (Settings -> Internet: on) or any Linux box with `make`,
`git` and a C++17 compiler.

It is deliberately not a marketing demo. Before a game is played it:

* downloads the release binary and verifies it against the published `.sha256`;
* clones `official-stockfish/Stockfish` at `edb0d9db6731067ec50ce619ff372b463bc4dd5d`
  (tag `sf_19`) and builds it here, with the same compiler and `ARCH` as Magic Chess;
* fetches the NNUE network and verifies its SHA-256;
* requires `bench 16 1 13` with `TalFactor=0` to equal Stockfish 19's node count
  on that machine, and stops otherwise;
* takes its openings from `official-stockfish/books` (the fishtest book), not from
  this project.

It then plays two matches with `cutechess-cli` 1.3.1 at a fixed node budget, each
opening with both colours — one between the two from-source builds, one with the
published binary — and reports W/D/L, the Elo interval, the per-colour split and
the terminations, with every game in a PGN.

## `mcbench.py`

All of the logic lives here, so the notebook stays readable and the logic can be
tested in CI (`.github/workflows/notebook-smoke.yml`) before it is run for real.

    python notebooks/mcbench.py smoke     # 2 openings, 1000 nodes, ~6 minutes
    python notebooks/mcbench.py prepare   # verified downloads + builds + identity gate
    python notebooks/mcbench.py run       # play the matches
    python notebooks/mcbench.py report    # tables, report.md, artifacts zip

`--pairs`, `--nodes`, `--book {8moves,project}`, `--sprt` and `--no-release-match`
change the experiment; `--work` changes where it writes (default `./mcbench`).

## `build_notebook.py`

Generates the `.ipynb` from plain Python strings, so the notebook can be edited
without fighting JSON escaping. Run `python notebooks/build_notebook.py` after
changing it.
