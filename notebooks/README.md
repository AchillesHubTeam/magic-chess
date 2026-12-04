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

Two details worth knowing before you run it:

* The referee is the official AppImage, unpacked with `--appimage-extract`. The
  tarball of the same version links Ubuntu 20.04's ICU and will not start on a
  22.04 or 24.04 host (Kaggle is 22.04).
* The repository is private, so the notebook asks for a GitHub token: it reads
  `GITHUB_TOKEN`/`GH_TOKEN` from the environment, or a Kaggle secret of either
  name (**Add-ons -> Secrets**). The token needs no scopes on your own account,
  but a launch that is going to download the release asset and clone the tag
  does need read access to the repository.

## `mcbench.py`

All of the logic lives here, so the notebook stays readable and the logic can be
tested in CI (`.github/workflows/notebook-smoke.yml`) before it is run for real.

    python notebooks/mcbench.py smoke     # 2 openings, 1000 nodes, ~6 minutes
    python notebooks/mcbench.py prepare   # verified downloads + builds + identity gate
    python notebooks/mcbench.py run       # play the matches
    python notebooks/mcbench.py report    # tables, report.md, artifacts zip

`--pairs`, `--nodes`, `--book {8moves,project}`, `--sprt` and `--no-release-match`
change the experiment; `--work` changes where it writes (default `./mcbench`).

The CI job has already run it on a public runner: the authenticated release
download, the Stockfish 19 build, the `TalFactor=0` gate (2,497,913 nodes on
both engines), the referee and an 80-game match at 15,000 nodes per move whose
pairing check passed.

## `build_notebook.py`

Generates the `.ipynb` from plain Python strings, so the notebook can be edited
without fighting JSON escaping. Run `python notebooks/build_notebook.py` after
changing it.
## `nibbler-colab.ipynb`

One cell. It builds this engine from the public GitHub repository inside
Colab and serves it as a UCI engine over HTTP, so a local GUI (Nibbler) can
analyse through a tunnel.

* clones `sfnnv19` and falls back to `main` only if the build fails;
* detects AVX-512/AVX2 from `/proc/cpuinfo`, sizes `Threads` from the CPU
  affinity and `Hash` from a third of the machine RAM;
* starts one engine process behind `POST /uci` and `GET /read`, with a
  blocking read, an automatic restart on a dead process and a watchdog;
* opens a tunnel with fallbacks (bore, then cloudflared, then localhost.run),
  prints the tunnel log of each attempt and never aborts when all of them
  fail - it keeps retrying and prints a new link when one succeeds.

The matching local side lives in `bridge/bridge2.py` and
`bridge/connect_stockfish.bat`: pure UCI passthrough, with the URL taken
from `--url`, `MC_URL`, `bridge_url.txt` or the `DEFAULT_URL` constant.
### Drive cache

* mounts Google Drive once per session (first run asks for authorisation);
* names each build `magic-chess-<commit>-<arch>` under
  `MyDrive/MagicChess/bin`, so a new commit or a different CPU triggers a
  rebuild and an unchanged one reuses the stored binary;
* verifies a cached binary with `uci`/`isready` before trusting it and
  rebuilds silently when the check fails;
* keeps the four newest binaries and deletes the rest.
