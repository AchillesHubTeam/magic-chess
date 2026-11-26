import json, os
from pathlib import Path

cells = []
def md(text):
    cells.append({"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)})
def code(text):
    cells.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
                  "source": text.strip("\n").splitlines(keepends=True)})

MD_INTRO = """
# Magic Chess vs Stockfish 19 — independent benchmark

This notebook measures the published Magic Chess the way an outsider would: it
downloads the **release binary** (checksum-verified), builds **official Stockfish
19 from its own repository** at the pinned upstream commit, and lets the official
**cutechess-cli** referee play the match. Nothing about the measurement is chosen
by the engine author.

**To run it on Kaggle:** *Settings → Internet → On* (the default is off), then
*Run all*. On a 4-core CPU session the whole notebook takes roughly 25–40 minutes:
about 10 for the two builds, about 4 per 100 games.

**Access.** While `AchillesHubTeam/magic-chess` is private, the notebook needs a
GitHub token: on Kaggle, *Add-ons → Secrets* → add `GITHUB_TOKEN` with read access
to the repository, and the first cell picks it up automatically. Public repository,
no token needed — and a public repository is also the only way somebody else can
re-run this run.

What makes it checkable rather than persuasive:

1. Every input is pinned by commit or by tag, and every download is verified by
   SHA-256 before it is used.
2. Stockfish 19 is cloned at `edb0d9db6731067ec50ce619ff372b463bc4dd5d` (tag
   `sf_19`) and built here, with the same compiler and the same `ARCH` as Magic
   Chess — no prebuilt binary of unknown provenance.
3. Before a single game is played, both engines must print the *same*
   `bench 16 1 13` node count with `TalFactor=0`. If they do not, the notebook
   stops. That check is what makes "the style layer is inert at 0" a fact about
   *this machine* instead of a claim in a README.
4. Openings come from `official-stockfish/books` (the fishtest book), not from
   this project, so the author cannot pick a friendlier set.
5. Every game is kept in a PGN, the command line is printed verbatim, and the
   per-colour split is reported next to the total, because a total can hide a
   large White/Black asymmetry.
"""

MD_CAVEATS = """
## How to read the result

The number that matters is the score with its 95% interval. At 600 games and an
even score that interval is about ±28 Elo, so a layer that costs or gains a
handful of Elo is *expected* to come out "not significant" — and that is the
honest answer, not a failure of the measurement. Spending twice the games on the
same engine pair shrinks the interval by about 30%, not by 100%.

Things this notebook deliberately does **not** claim:

* **Strength per node, not per second.** Both engines get the same node budget,
  so a faster binary cannot win by being faster. The release build is PGO-tuned
  and the Stockfish build here is not, so the *release* match slightly favours
  Magic Chess on wall-clock terms and neither on node terms.
* **One machine, one opening set, one time control.** Everything here is
  reproducible on this runner, not universal.
* **Shared CPUs.** Kaggle runners are virtualised and shared; threads and
  concurrency are pinned to 1 and 2 so timing jitter cannot change the search.
* **Adjudication.** Games are drawn by rule or after 300 full moves; the report
  prints how many ended each way, so adjudicated draws are never hidden.

To change the experiment, edit the `CONFIG` cell: `pairs` (more openings, tighter
interval), `nodes` (a different budget), `book=\"project\"` (this project's 52
openings, for a direct comparison with the numbers in `docs/RESULTS.md`).
"""

CELL_SETUP = """
# One module holds all the logic. It lives in the same repository, so this notebook
# stays readable and the logic can be tested in CI before anyone runs it here.
import hashlib, os, subprocess, sys, urllib.error, urllib.request
from pathlib import Path

REPO = "AchillesHubTeam/magic-chess"
WORK = Path("/kaggle/working") if Path("/kaggle/working").is_dir() else Path.cwd()
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "python-chess"], check=True)


def github_token():
    # A token is only needed while the repository is private.
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    try:  # Kaggle: Add-ons -> Secrets -> add GITHUB_TOKEN
        from kaggle_secrets import UserSecretsClient
        return UserSecretsClient().get_secret("GITHUB_TOKEN")
    except Exception:
        return None


def fetch_module():
    # Download notebooks/mcbench.py, anonymously or with a token.
    path = "notebooks/mcbench.py"
    token = github_token()
    headers = {"User-Agent": "magic-chess-benchmark"}
    url = "https://raw.githubusercontent.com/%s/main/%s" % (REPO, path)
    if token:
        os.environ["GITHUB_TOKEN"] = token          # mcbench picks it up from here
        headers["Authorization"] = "Bearer " + token
        headers["Accept"] = "application/vnd.github.raw"
        url = "https://api.github.com/repos/%s/contents/%s?ref=main" % (REPO, path)
    target = WORK / "mcbench.py"
    print("fetching", url.split("?")[0])
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as response:
            target.write_bytes(response.read())
    except urllib.error.HTTPError as error:
        raise SystemExit(
            "Could not download mcbench.py (HTTP %d). "
            "If %s is private, add a GitHub token on Kaggle "
            "(Add-ons -> Secrets -> GITHUB_TOKEN, with read access to this repository) "
            "and re-run this cell." % (error.code, REPO))
    return target


try:
    import mcbench
except ImportError:
    sys.path.insert(0, str(WORK))
    fetch_module()
    import mcbench

print("mcbench", mcbench.MAGIC_TAG, "pinned stockfish", mcbench.SF_COMMIT[:12])
print("repository access:", "token" if github_token() else "anonymous")
print("module sha256", hashlib.sha256(Path(mcbench.__file__).read_bytes()).hexdigest())
"""

CELL_CONFIG = """
# Everything that decides the measurement.
CONFIG = dict(
    pairs=300,        # 300 openings x 2 colours = 600 games
    nodes=15000,      # per move, identical for both engines (the project protocol)
    concurrency=2,    # games in parallel; keeps a 4-core runner from oversubscribing
    threads=1,        # engines are single-threaded so the search is deterministic
    hash_mb=64,
    maxmoves=300,     # adjudicate as a draw after 300 full moves
    book="8moves",    # "8moves" = official-stockfish/books, "project" = this repo
    match_source=True,   # from-source build of both engines (symmetric)
    match_release=True,  # the published binary vs the same Stockfish build
)
CONFIG
"""

CELL_ENV = """
ctx = mcbench.Context(**CONFIG)
ctx.step_env()   # fails fast if this CPU cannot run the pinned builds
"""

CELL_PREPARE = """
# ~10 minutes: release download + checksum, two clones, the verified NNUE net, two
# builds, the identity gate, the referee, the opening set. Any failure aborts here,
# before a game is played.
ctx.prepare()
"""

CELL_FACTS = """
import json
print(json.dumps(ctx.facts, indent=2, default=str))
"""

CELL_MATCH_A = """
# Symmetric match: both engines compiled here, with the same compiler and ARCH flag.
engines = [
    {"cmd": str(ctx.magic_bin), "name": "MagicChess-source", "options": ["option.TalFactor=100"]},
    {"cmd": str(ctx.sf_bin), "name": "Stockfish19-source", "options": []},
]
result_source = ctx.play(engines, "match-source")
ctx.results = [result_source]
"""

CELL_MATCH_B = """
# Release match: exactly the binary a user downloads today.
if ctx.cfg["match_release"]:
    engines = [
        {"cmd": str(ctx.magic_release), "name": "MagicChess-release", "options": ["option.TalFactor=100"]},
        {"cmd": str(ctx.sf_bin), "name": "Stockfish19-source", "options": []},
    ]
    result_release = ctx.play(engines, "match-release")
    ctx.results = [result_source, result_release]
ctx.save()
"""

CELL_REPORT = """
# Tables, the Elo interval, the colour split, the terminations, and a zip of every
# PGN, log and JSON file the run produced.
report_path = ctx.write_report()
"""

CELL_MD = """
`report.md` and `mcbench-artifacts.zip` are now in the notebook output directory
(`/kaggle/working`). Download the zip from the *Output* panel: it contains the
PGN of every game, the referee log, the exact command line, and the JSON summary.
"""

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
        "kaggle": {"accelerator": "none", "dataSources": [], "isInternetEnabled": True,
                   "language": "python", "sourceType": "notebook", "kernelSources": []},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

md(MD_INTRO)
code(CELL_SETUP)
md("## 1. Configure the measurement")
code(CELL_CONFIG)
md("## 2. Environment\n\nA Kaggle runner is a shared virtual machine. This shows what it is, so the\nnumbers can be reproduced or dismissed on the facts.")
code(CELL_ENV)
md("""## 3. Verify and build

Downloads the release archive and checks it against the published `.sha256`,
clones Stockfish 19 at the pinned commit, fetches the NNUE network and verifies
it, builds both engines with the same flags, and refuses to continue unless
`TalFactor=0` reproduces Stockfish 19's bench node count on this machine.""")
code(CELL_PREPARE)
md("### Evidence collected so far")
code(CELL_FACTS)
md("""## 4. Match 1 — builds compiled here (symmetric)

Both engines come from source with identical `make` flags, so this isolates the
style layer. Games are played at a fixed node budget; each position is played
twice, once with each colour.""")
code(CELL_MATCH_A)
md("""## 5. Match 2 — the published binary

The same protocol against the exact binary from the `v1.1.0` release.""")
code(CELL_MATCH_B)
md("## 6. Report and artifacts")
code(CELL_REPORT)
md(CELL_MD)
md(MD_CAVEATS)

with open("notebooks/kaggle-benchmark.ipynb", "w", encoding="utf-8", newline="\n") as handle:
    handle.write(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")
print("cells:", len(nb["cells"]))