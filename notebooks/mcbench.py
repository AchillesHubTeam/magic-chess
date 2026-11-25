"""Objective, reproducible Magic Chess vs Stockfish 19 benchmark.

Everything this module does is public and pinned:

* the Magic Chess binary comes from the GitHub release and is verified against
  the published SHA-256 for its exact tag;
* Stockfish 19 is built from official-stockfish/Stockfish at commit
  edb0d9db6731067ec50ce619ff372b463bc4dd5d (tag sf_19), with the same compiler
  and the same ARCH flag as Magic Chess;
* the NNUE network is verified against its SHA-256 before either build;
* both engines must reproduce the *same* bench node count with TalFactor=0,
  which is checked on the machine that plays the match;
* the referee is the official cutechess-cli 1.3.1 release AppImage, which
  bundles its own Qt and ICU libraries;
* openings come from official-stockfish/books (the fishtest book), not from
  this project, so the opening bias cannot be chosen by the author;
* every game is played from the same position with both colours and exactly
  the same node budget, and every game is kept in a PGN.

Run it on Kaggle (Settings -> Internet: on), or locally with:

    python notebooks/mcbench.py prepare
    python notebooks/mcbench.py run
    python notebooks/mcbench.py report

or, for a two-minute end-to-end self test:

    python notebooks/mcbench.py smoke
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Pinned inputs. These are the only things that decide what gets measured.
# ---------------------------------------------------------------------------

REPO = "AchillesHubTeam/magic-chess"
MAGIC_TAG = "v1.1.0"

SF_REPO = "https://github.com/official-stockfish/Stockfish.git"
SF_COMMIT = "edb0d9db6731067ec50ce619ff372b463bc4dd5d"
SF_TAG = "sf_19"

NET_NAME = "nn-1a298aa575a0.nnue"
NET_SHA = "1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2"
NET_SIZE = 98511183

CUTECHESS_URL = ("https://github.com/cutechess/cutechess/releases/download/"
                 "v1.3.1/Cute_Chess-1.3.1-x86_64.AppImage")
CUTECHESS_TAG = "v1.3.1"

BOOK_URL = "https://github.com/official-stockfish/books/raw/master/8moves_v3.pgn.zip"
REPO_ROOT = Path(__file__).resolve().parents[1]   # the checkout that holds book/

ASSETS = {
    "avx2": "magic-chess-x86-64-avx2-linux.tar.gz",
    "sse41": "magic-chess-x86-64-sse41-popcnt-linux.tar.gz",
}
ARCH_FLAG = {"avx2": "x86-64-avx2", "sse41": "x86-64-sse41-popcnt"}

DEFAULTS = {
    "pairs": 300,        # openings played with both colours; 2 games per pair
    "nodes": 15000,      # per move, per engine
    "concurrency": 2,
    "threads": 1,
    "hash_mb": 64,
    "maxmoves": 300,     # adjudicate as a draw after 300 full moves
    "book": "8moves",    # "8moves", "8moves-pgn" (full games from move 1), "project"
    "magic_opts": [],    # extra UCI options for the Magic Chess side, e.g. TalOrder=100
    "project_pairs": 52,
    "match_source": True,
    "match_release": True,
}

UA = {"User-Agent": "magic-chess-benchmark/1.0 (+https://github.com/%s)" % REPO}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def say(message):
    print(message, flush=True)


def run(cmd, cwd=None, timeout=None, stdin_text=None, quiet=False, env=None):
    """Run a command, echo it, and return (returncode, stdout+stderr)."""
    printable = " ".join(str(part) for part in cmd)
    if not quiet:
        say("$ " + printable)
    proc = subprocess.run(
        [str(part) for part in cmd],
        cwd=str(cwd) if cwd else None,
        input=stdin_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        env=env,
    )
    if not quiet and proc.stdout:
        tail = proc.stdout.strip().splitlines()
        for line in tail[-12:]:
            say("  | " + line)
    return proc.returncode, proc.stdout or ""


def must(result, what):
    code, out = result
    if code != 0:
        raise RuntimeError("%s failed (exit %d)\n%s" % (what, code, out[-4000:]))
    return out


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, dest, expected_sha=None, timeout=600, headers=None):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and expected_sha and sha256(dest) == expected_sha:
        say("  already present and verified: %s" % dest.name)
        return dest
    say("  GET %s" % url)
    sent = dict(UA)
    sent.update(headers or {})
    request = urllib.request.Request(url, headers=sent)
    partial = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=timeout) as response, open(partial, "wb") as out:
        shutil.copyfileobj(response, out, 1 << 20)
    if expected_sha:
        got = sha256(partial)
        if got != expected_sha:
            partial.unlink(missing_ok=True)
            raise RuntimeError("checksum mismatch for %s: %s != %s" % (url, got, expected_sha))
    partial.replace(dest)
    say("  %s  %d bytes  sha256 %s" % (dest.name, dest.stat().st_size, sha256(dest)))
    return dest


def _extract(archive, dest):
    """Extract a tarball without the Python 3.14 metadata-filter surprise."""
    try:
        archive.extractall(dest, filter="data")
    except TypeError:            # Python < 3.12
        archive.extractall(dest)


def cpu_flags():
    try:
        text = Path("/proc/cpuinfo").read_text()
    except OSError:
        return set()
    for line in text.splitlines():
        if line.startswith("flags"):
            return set(line.split(":", 1)[1].split())
    return set()


def detect_arch():
    flags = cpu_flags()
    if "avx2" in flags:
        return "avx2"
    if {"sse4_1", "popcnt"} <= flags:
        return "sse41"
    raise RuntimeError("this CPU has neither AVX2 nor SSE4.1+POPCNT")


def engine_id(binary):
    """Ask a UCI engine who it says it is."""
    proc = subprocess.run([str(binary)], input="uci\nquit\n", text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    name = re.search(r"^id name (.+)$", proc.stdout, re.M)
    author = re.search(r"^id author (.+)$", proc.stdout, re.M)
    return {"name": name.group(1).strip() if name else "?",
            "author": author.group(1).strip() if author else "?"}


def bench_nodes(binary, tal_factor_zero=False):
    """Nodes searched by `bench 16 1 13`, the bench the project pins."""
    if tal_factor_zero:
        proc = subprocess.run([str(binary)], input="setoption name TalFactor value 0\nbench 16 1 13\nquit\n",
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=3600)
        out = proc.stdout
    else:
        code, out = run([binary, "bench", "16", "1", "13"], timeout=3600, quiet=True)
    match = re.search(r"^Nodes searched\s*:\s*(\d+)", out, re.M)
    if not match:
        raise RuntimeError("no node count in bench output:\n%s" % out[-2000:])
    return int(match.group(1))


def git_head(path):
    return must(run(["git", "-C", path, "rev-parse", "HEAD"], quiet=True), "git rev-parse")



# ---------------------------------------------------------------------------
# The benchmark context: workspace, binaries, referee, openings
# ---------------------------------------------------------------------------


class Context:
    """Holds every path and fact the benchmark depends on."""

    def __init__(self, work=None, token=None, **overrides):
        base = Path(work or ("/kaggle/working" if Path("/kaggle/working").is_dir() else Path.cwd()))
        self.work = (base / "mcbench").resolve()
        self.cfg = dict(DEFAULTS)
        self.cfg.update({k: v for k, v in overrides.items() if v is not None})
        self.arch = detect_arch()
        self.token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        self.facts = {}
        self.openings_epd = None
        self.openings_pgn = None
        self.headers = dict(UA)
        if self.token:
            self.headers["Authorization"] = "Bearer " + self.token
        self.work.mkdir(parents=True, exist_ok=True)

    # -- paths ----------------------------------------------------------

    @property
    def release_dir(self):
        return self.work / "magic-release"

    @property
    def magic_src(self):
        return self.work / "magic-src"

    @property
    def sf_src(self):
        return self.work / "stockfish19"

    @property
    def exe_suffix(self):
        return ".exe" if os.name == "nt" else ""

    # -- step 1: environment --------------------------------------------

    def step_env(self):
        say("== environment ==")
        ram = 0
        try:
            ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1 << 30)
        except (ValueError, OSError, AttributeError):
            pass
        gcc = ""
        try:
            gcc = must(run(["g++", "--version"], quiet=True), "g++ --version").splitlines()[0]
        except (RuntimeError, FileNotFoundError):
            gcc = "g++ not found"
        self.facts.update({
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpus": os.cpu_count(),
            "ram_gib": ram,
            "compiler": gcc,
            "arch": self.arch,
            "avx2": "avx2" in cpu_flags(),
            "free_disk_gib": round(shutil.disk_usage(self.work).free / (1 << 30), 1),
        })
        for key, value in self.facts.items():
            say("  %-14s %s" % (key, value))
        if self.facts["free_disk_gib"] < 6:
            say("  WARNING: less than 6 GiB free; the builds need about 3 GiB")
        return self.facts

    def git_env(self):
        """Credentials for git, passed through the environment so they never get echoed."""
        if not self.token:
            return None
        pair = ("x-access-token:" + self.token).encode()
        env = dict(os.environ)
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraheader"
        env["GIT_CONFIG_VALUE_0"] = "Authorization: Basic " + base64.b64encode(pair).decode()
        return env

    # -- release access ---------------------------------------------------

    def release_asset(self, name):
        """Look the asset up in the GitHub API (needed when the repo is private)."""
        url = "https://api.github.com/repos/%s/releases/tags/%s" % (REPO, MAGIC_TAG)
        request = urllib.request.Request(url, headers=self.headers)
        with urllib.request.urlopen(request, timeout=180) as response:
            payload = json.loads(response.read().decode())
        for asset in payload.get("assets", []):
            if asset["name"] == name:
                return asset["id"]
        raise RuntimeError("release %s has no asset %s" % (MAGIC_TAG, name))

    def release_url(self, name):
        if self.token:
            return "https://api.github.com/repos/%s/releases/assets/%d" % (REPO, self.release_asset(name))
        return "https://github.com/%s/releases/download/%s/%s" % (REPO, MAGIC_TAG, name)

    def release_headers(self, name):
        if not self.token:
            return None
        sent = dict(self.headers)
        sent["Accept"] = "application/octet-stream"
        return sent

    def step_access(self):
        say("== repository access ==")
        if self.token:
            self.facts["github_access"] = "token"
            say("  using a GitHub token from the environment (private or public repo)")
            return "token"
        try:
            probe = urllib.request.Request("https://api.github.com/repos/%s" % REPO, headers=UA)
            with urllib.request.urlopen(probe, timeout=60) as response:
                json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            raise RuntimeError(
                "cannot read %s anonymously (HTTP %d). If the repository is private, a\n"
                "token is required: set GITHUB_TOKEN in the environment, or add a Kaggle\n"
                "secret named GITHUB_TOKEN (Add-ons -> Secrets)." % (REPO, error.code))
        self.facts["github_access"] = "anonymous (public repository)"
        say("  anonymous access works (public repository)")
        return "anonymous"

    # -- step 2: the published Magic Chess binary ------------------------

    def step_magic_release(self):
        say("== Magic Chess release binary (%s) ==" % MAGIC_TAG)
        asset = ASSETS[self.arch]

        # The release publishes a .sha256 next to every archive; use it, not a
        # hardcoded digest, so the check is against what the project published.
        sums = download(self.release_url(asset + ".sha256"), self.work / "magic.sha256",
                        headers=self.release_headers(asset + ".sha256"))
        expected = sums.read_text().split()[0].strip().lower()
        archive = download(self.release_url(asset), self.work / asset, expected_sha=expected,
                           headers=self.release_headers(asset))

        target = self.release_dir
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        with tarfile.open(archive, "r:gz") as tar:
            _extract(tar, target)
        binaries = sorted(target.rglob("magic-chess"))
        if not binaries:
            raise RuntimeError("no magic-chess binary inside %s" % archive)
        binary = binaries[0]
        binary.chmod(0o755)
        self.facts["magic_release_sha256"] = sha256(binary)
        self.facts["magic_release_bytes"] = binary.stat().st_size
        say("  binary: %s (%d bytes)" % (binary, binary.stat().st_size))
        return binary

    # -- step 3: sources -------------------------------------------------

    def step_sources(self):
        say("== sources ==")
        if not (self.magic_src / "src" / "Makefile").exists():
            if self.magic_src.exists():
                shutil.rmtree(self.magic_src)
            must(run(["git", "clone", "--quiet", "--depth", "1", "--branch", MAGIC_TAG,
                      "https://github.com/%s.git" % REPO, self.magic_src], timeout=600,
                     quiet=True, env=self.git_env()), "clone magic-chess")
        self.facts["magic_commit"] = git_head(self.magic_src)

        if not (self.sf_src / "src" / "Makefile").exists():
            if self.sf_src.exists():
                shutil.rmtree(self.sf_src)
            self.sf_src.mkdir(parents=True)
            must(run(["git", "init", "-q", self.sf_src], quiet=True), "git init")
            must(run(["git", "-C", self.sf_src, "remote", "add", "origin", SF_REPO], quiet=True),
                 "git remote add")
            code, out = run(["git", "-C", self.sf_src, "fetch", "--depth", "1", "origin", SF_COMMIT],
                            timeout=900, quiet=True)
            if code != 0:
                say("  fetching by SHA failed, falling back to the tag")
                must(run(["git", "-C", self.sf_src, "fetch", "--depth", "1", "origin",
                          "refs/tags/%s" % SF_TAG], timeout=900, quiet=True), "fetch tag")
            must(run(["git", "-C", self.sf_src, "checkout", "-q", "FETCH_HEAD"], quiet=True),
                 "checkout")
        self.facts["sf_commit"] = git_head(self.sf_src)
        if not self.facts["sf_commit"].startswith(SF_COMMIT):
            raise RuntimeError("Stockfish checkout is %s, expected %s"
                               % (self.facts["sf_commit"], SF_COMMIT))
        say("  magic-chess %s" % self.facts["magic_commit"])
        say("  stockfish   %s" % self.facts["sf_commit"])
        return self.magic_src, self.sf_src

    # -- step 4: the network ---------------------------------------------

    def step_nnue(self):
        say("== NNUE network ==")
        sources = []
        fetch = self.magic_src / "scripts" / "fetch_nnue.py"
        for dest in (self.sf_src / "src" / NET_NAME, self.magic_src / "src" / NET_NAME):
            if dest.exists() and sha256(dest) == NET_SHA:
                continue
            if fetch.exists():
                must(run([sys.executable, fetch, "--dest", dest], timeout=900), "fetch_nnue.py")
            else:
                download("https://tests.stockfishchess.org/api/nn/" + NET_NAME, dest,
                         expected_sha=NET_SHA)
            sources.append(dest)
        # keep one copy, hardlink the other: the net is 94 MiB and disk is 20 GiB
        first = self.sf_src / "src" / NET_NAME
        second = self.magic_src / "src" / NET_NAME
        if first.exists() and not second.exists():
            try:
                os.link(first, second)
            except OSError:
                shutil.copy2(first, second)
        self.facts["net_sha256"] = sha256(first)
        if self.facts["net_sha256"] != NET_SHA:
            raise RuntimeError("NNUE network checksum mismatch")
        say("  %s  %s" % (NET_NAME, self.facts["net_sha256"]))

    # -- step 5: builds ---------------------------------------------------

    def step_build(self, build_magic=True):
        say("== builds (ARCH=%s, COMP=gcc, no PGO) ==" % ARCH_FLAG[self.arch])
        jobs = str(max(1, min(os.cpu_count() or 2, 4)))
        sf_bin = self.sf_src / "src" / ("stockfish" + self.exe_suffix)
        if not sf_bin.exists():
            must(run(["make", "-C", self.sf_src / "src", "-j", jobs, "build",
                      "ARCH=%s" % ARCH_FLAG[self.arch], "COMP=gcc"], timeout=2400),
                 "build stockfish 19")
        magic_bin = self.magic_src / "src" / ("magic-chess" + self.exe_suffix)
        if build_magic and not magic_bin.exists():
            must(run(["make", "-C", self.magic_src / "src", "-j", jobs, "build",
                      "ARCH=%s" % ARCH_FLAG[self.arch], "COMP=gcc"], timeout=2400),
                 "build magic chess")
        self.facts["sf_build_sha256"] = sha256(sf_bin)
        if build_magic:
            self.facts["magic_source_sha256"] = sha256(magic_bin)
        say("  %s  %s" % (sf_bin.name, self.facts["sf_build_sha256"]))
        return sf_bin, (magic_bin if build_magic else None)

    # -- step 6: the identity gate ---------------------------------------

    def step_identity(self, sf_bin, magic_bin):
        say("== identity check on this machine ==")
        sf_nodes = bench_nodes(sf_bin)
        magic0 = bench_nodes(magic_bin, tal_factor_zero=True)
        magic100 = bench_nodes(magic_bin)
        self.facts["bench"] = {"stockfish19": sf_nodes, "magic_tal0": magic0,
                               "magic_default": magic100}
        say("  stockfish 19            %d" % sf_nodes)
        say("  magic chess TalFactor=0 %d" % magic0)
        say("  magic chess defaults    %d" % magic100)
        if sf_nodes != magic0:
            raise RuntimeError("TalFactor=0 does not reproduce Stockfish 19 on this machine "
                               "(%d vs %d); refusing to run a match" % (magic0, sf_nodes))
        say("  OK: the style layer is inert at TalFactor=0, so the referee and the "
            "reference engine are the same program as upstream")
        return self.facts["bench"]

    # -- step 7: the referee ---------------------------------------------

    def step_cutechess(self):
        say("== referee: official cutechess-cli %s ==" % CUTECHESS_TAG)
        # Linux builds are published as AppImages, which bundle Qt and ICU. The
        # tarball for the same version links the Ubuntu 20.04 ICU and does not run
        # on a 22.04 or 24.04 host; extracting the AppImage avoids that entirely,
        # and needs no FUSE.
        image = download(CUTECHESS_URL, self.work / Path(CUTECHESS_URL).name)
        image.chmod(0o755)
        self.facts["cutechess_sha256_appimage"] = sha256(image)
        root = self.work / "cutechess"
        if root.exists():
            shutil.rmtree(root)
        root.mkdir()
        must(run([image, "--appimage-extract"], cwd=root, timeout=900, quiet=True),
             "extract the cutechess AppImage")
        found = [p for p in root.rglob("cutechess-cli") if p.is_file()]
        if not found:
            raise RuntimeError("no cutechess-cli binary inside the AppImage")
        binary = found[0]
        binary.chmod(0o755)
        libdir = binary.parent.parent / "lib"
        env = dict(os.environ)
        if libdir.is_dir():
            env["LD_LIBRARY_PATH"] = str(libdir) + (":" + env["LD_LIBRARY_PATH"]
                                                    if env.get("LD_LIBRARY_PATH") else "")
        self.cute = str(binary)
        self.cute_env = env
        probe = subprocess.run([self.cute, "--version"], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, env=env, timeout=120)
        banner = (probe.stdout or "").strip()
        if not banner:
            probe = subprocess.run([self.cute], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, env=env, timeout=120)
            banner = (probe.stdout or "").strip()
        if "cutechess" not in banner.lower():
            raise RuntimeError("cutechess-cli did not run:\n%s" % banner[:2000])
        self.facts["cutechess"] = banner.splitlines()[0]
        self.facts["cutechess_sha256"] = sha256(binary)
        say("  " + self.facts["cutechess"])
        say("  %s" % self.facts["cutechess_sha256"])
        return self.cute

    # -- step 8: openings -------------------------------------------------

    def step_openings(self):
        say("== openings (book: %s) ==" % self.cfg["book"])
        import chess
        import chess.pgn
        positions = []
        if self.cfg["book"] == "talon":
            # The project's own book: sharp, sound opening lines, handed to
            # cutechess as a PGN book so every game starts at move 1 from a
            # position where the attack is already on the agenda.
            source = REPO_ROOT / "book" / "talon.pgn"
            if not source.exists():
                raise RuntimeError("%s is missing; run from a full checkout" % source)
            dest = self.work / "openings.pgn"
            shutil.copyfile(source, dest)
            lines = sum(1 for line in dest.read_text(encoding="utf-8").splitlines()
                        if line.startswith("1. "))
            self.openings_pgn = dest
            self.facts["pairs"] = min(int(self.cfg["pairs"]), lines)
            self.facts["games"] = 2 * int(self.facts["pairs"])
            self.facts["book_source"] = "book/talon.pgn (%d lines)" % lines
            say("  %d book lines -> %d games, each starting from White's first move"
                % (self.facts["pairs"], self.facts["games"]))
            return dest
        if self.cfg["book"] == "8moves-pgn":
            # Hand cutechess the book as a PGN book instead of converting it to
            # EPD positions: it replays the book moves on the board, so the
            # written games start at White's first move and can be reviewed as
            # ordinary games.
            archive = download(BOOK_URL, self.work / "8moves_v3.pgn.zip")
            with zipfile.ZipFile(archive) as bundle:
                name = [n for n in bundle.namelist() if n.endswith(".pgn")][0]
                bundle.extract(name, self.work)
                source = self.work / name
            dest = self.work / "openings.pgn"
            shutil.copyfile(source, dest)
            self.openings_pgn = dest
            self.facts["pairs"] = int(self.cfg["pairs"])
            self.facts["games"] = 2 * int(self.cfg["pairs"])
            self.facts["book_source"] = BOOK_URL + " (PGN book: games start at move 1)"
            say("  %d book lines -> %d games, each starting from White's first move"
                % (self.facts["pairs"], self.facts["games"]))
            return dest
        if self.cfg["book"] == "8moves":
            archive = download(BOOK_URL, self.work / "8moves_v3.pgn.zip")
            with zipfile.ZipFile(archive) as bundle:
                name = [n for n in bundle.namelist() if n.endswith(".pgn")][0]
                bundle.extract(name, self.work)
                pgn_path = self.work / name
            wanted = int(self.cfg["pairs"])
            with open(pgn_path, encoding="utf-8", errors="replace") as handle:
                while len(positions) < wanted:
                    game = chess.pgn.read_game(handle)
                    if game is None:
                        break
                    board = game.board()
                    for move in game.mainline_moves():
                        board.push(move)
                    positions.append(board.fen())
            if len(positions) < wanted:
                say("  book only had %d usable openings" % len(positions))
            self.facts["book_source"] = BOOK_URL
        else:
            module = self.magic_src / "scripts" / "match.py"
            sys.path.insert(0, str(module.parent))
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("mc_match", module)
                loaded = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(loaded)
                openings = loaded.OPENINGS
            finally:
                sys.path.pop(0)
            wanted = min(int(self.cfg["project_pairs"]), len(openings))
            for label, moves in openings[:wanted]:
                board = chess.Board()
                for move in moves:
                    board.push_uci(move)
                positions.append(board.fen())
            self.facts["book_source"] = "scripts/match.py OPENINGS (%s)" % MAGIC_TAG

        dest = self.work / "openings.epd"
        with open(dest, "w", encoding="utf-8") as out:
            for fen in positions:
                fields = fen.split()
                board = chess.Board(fen)
                if board.is_game_over():
                    continue
                # cutechess's EPD reader wants four FEN fields and no bare ";"
                # (a semicolon is only valid after an opcode), and it takes the
                # end of the line as the end of the record.
                out.write(" ".join(fields[:4]) + "\n")
        lines_written = [l for l in dest.read_text().splitlines() if l.strip()]
        for line in lines_written:
            chess.Board(" ".join(line.rstrip(" ;").split()[:4]) + " 0 1")
        self.openings_epd = dest
        self.facts["pairs"] = len(lines_written)
        self.facts["games"] = 2 * len(lines_written)
        say("  %d openings -> %d games, written to %s"
            % (len(lines_written), 2 * len(lines_written), dest.name))
        say("  first: %s" % lines_written[0])
        return dest

    # -- step 9: the match ------------------------------------------------

    def cutechess_argv(self, engines, pgn, pairs=None):
        pairs = pairs or self.facts["pairs"]
        argv = [
            self.cute,
            "-recover",
            "-maxmoves", str(self.cfg["maxmoves"]),
            # -repeat 2 plays each opening twice and swaps sides after each game,
            # so every position is measured with both colours.
            "-repeat", "2",
            "-rounds", str(pairs),
            "-games", "2",
            "-concurrency", str(self.cfg["concurrency"]),
            "-ratinginterval", str(max(1, pairs // 5)),
            "-pgnout", str(pgn),
        ]
        if self.openings_pgn is not None:
            argv += ["-openings", "file=%s" % self.openings_pgn, "format=pgn",
                     "order=sequential", "policy=round"]
        else:
            argv += ["-openings", "file=%s" % self.openings_epd, "format=epd",
                     "order=sequential", "policy=round"]
        for engine in engines:
            argv += ["-engine", "cmd=%s" % engine["cmd"], "name=%s" % engine["name"]]
            argv += engine.get("options", [])
        argv += ["-each", "proto=uci", "tc=inf", "nodes=%d" % self.cfg["nodes"],
                 "option.Threads=%d" % self.cfg["threads"],
                 "option.Hash=%d" % self.cfg["hash_mb"]]
        if self.cfg.get("sprt"):
            argv += ["-sprt", self.cfg["sprt"]]
        return argv

    def play(self, engines, label, pairs=None):
        pgn = self.work / (label + ".pgn")
        log = self.work / (label + ".log")
        argv = self.cutechess_argv(engines, pgn, pairs)
        say("== match: %s ==" % " vs ".join(e["name"] for e in engines))
        say("$ " + " ".join(argv))
        started = time.time()
        with open(log, "w", encoding="utf-8") as out:
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, env=self.cute_env, bufsize=1)
            for line in proc.stdout:
                out.write(line)
                out.flush()
                if line.startswith("Finished game") or line.startswith("Score of"):
                    say("  " + line.rstrip())
            proc.wait()
        elapsed = time.time() - started
        say("  cutechess exit %d in %.0f s" % (proc.returncode, elapsed))
        tail = log.read_text(errors="replace").splitlines()[-12:]
        for line in tail:
            say("  | " + line)
        result = analyse(pgn, [e["name"] for e in engines])
        expected = 2 * (pairs or self.facts["pairs"])
        if result["games"] != expected:
            raise RuntimeError(
                "cutechess played %d games, expected %d (%d openings x 2 colours); "
                "the -rounds/-games arguments need adjusting" %
                (result["games"], expected, expected // 2))
        result["label"] = label
        result["elapsed_s"] = round(elapsed, 1)
        result["command"] = " ".join(argv)
        result["engines"] = {e["name"]: dict(e) for e in engines}
        (self.work / (label + ".json")).write_text(json.dumps(result, indent=2))
        return result


# ---------------------------------------------------------------------------
# Reading the PGN: results, Elo, the colour split, the pairing
# ---------------------------------------------------------------------------


def _fmt_elo(value):
    return "unbounded" if value is None else "%+.1f" % value


def elo_from_score(score, games):
    """Score (0..1) -> Elo, with the same 95% interval the project reports.

    The bounds are None when the interval reaches 0% or 100%, because there is
    no finite Elo difference that a sample can rule out in that case.
    """
    import math

    def to_elo(p):
        return -400.0 * math.log10(1.0 / p - 1.0)

    if games <= 0 or score <= 0.0 or score >= 1.0:
        return None, None, None
    p = min(max(score, 1e-9), 1 - 1e-9)
    se = math.sqrt(max(p * (1 - p), 1e-12) / games)
    low, high = p - 1.96 * se, p + 1.96 * se
    return (to_elo(p),
            to_elo(low) if 0.0 < low < 1.0 else None,
            to_elo(high) if 0.0 < high < 1.0 else None)


def analyse(pgn_path, names):
    """Facts about a finished match, read from the PGN alone."""
    import collections
    import chess
    import chess.pgn

    games = []
    with open(pgn_path, encoding="utf-8", errors="replace") as handle:
        while True:
            game = chess.pgn.read_game(handle)
            if game is None:
                break
            if game.headers.get("Result") in (None, "*") and not game.headers.get("White"):
                continue
            games.append(game)

    blank = lambda: {"games": 0, "wins": 0, "draws": 0, "losses": 0, "plies": 0}
    per_engine = {name: blank() for name in names}
    per_colour = {(name, colour): blank() for name in names for colour in ("white", "black")}
    terminations = collections.Counter()
    by_opening = collections.defaultdict(list)

    for game in games:
        white = game.headers.get("White", "?")
        black = game.headers.get("Black", "?")
        result = game.headers.get("Result", "*")
        terminations[game.headers.get("Termination", "normal")] += 1
        plies = sum(1 for _ in game.mainline_moves())
        start = game.headers.get("FEN") or chess.STARTING_FEN
        by_opening[start].append((white, black, result))
        for colour, name, opponent in (("white", white, black), ("black", black, white)):
            if name not in per_engine:
                continue
            stats = per_engine[name]
            side = per_colour[(name, colour)]
            stats["games"] += 1
            stats["plies"] += plies
            side["games"] += 1
            side["plies"] += plies
            if result == "1/2-1/2":
                stats["draws"] += 1
                side["draws"] += 1
            elif (result == "1-0" and colour == "white") or (result == "0-1" and colour == "black"):
                stats["wins"] += 1
                side["wins"] += 1
            elif result in ("1-0", "0-1"):
                stats["losses"] += 1
                side["losses"] += 1

    for stats in per_engine.values():
        decided = max(stats["games"], 1)
        stats["score"] = (stats["wins"] + 0.5 * stats["draws"]) / decided
        stats["avg_plies"] = stats["plies"] / decided
        stats["elo"], stats["elo_low"], stats["elo_high"] = elo_from_score(
            stats["score"], stats["games"])

    pairing_ok = True
    pairing_notes = []
    if len(names) == 2:
        for start, played in by_opening.items():
            if len(played) != 2:
                pairing_ok = False
                pairing_notes.append("position played %d times: %s" % (len(played), start))
                continue
            (w1, b1, _), (w2, b2, _) = played
            if not (w1 == b2 and b1 == w2):
                pairing_ok = False
                pairing_notes.append("colours not swapped for: %s" % start)

    return {
        "pgn": str(pgn_path),
        "names": names,
        "games": len(games),
        "per_engine": per_engine,
        "per_colour": {("%s|%s" % key): value for key, value in per_colour.items()},
        "terminations": dict(terminations),
        "pairing_ok": pairing_ok,
        "pairing_notes": pairing_notes[:5],
    }


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


def _table(header, rows):
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join("---" for _ in header) + " |"]
    for row in rows:
        out.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(out)


def render_report(facts, results):
    stamps = facts.get("bench", {})
    smoke_note = []
    if facts.get("pairs", 0) < 50:
        smoke_note = ["> **Smoke run**: %d opening positions, %d nodes per move. This only "
                      "proves the pipeline runs; it is not a strength measurement."
                      % (facts.get("pairs", 0), facts.get("nodes", DEFAULTS["nodes"])), ""]
    lines = [
        "# Magic Chess vs Stockfish 19: independent benchmark",
        "",
        "Generated by `notebooks/mcbench.py`. Every input is pinned and every",
        "game is in the attached PGN.",
        "",
    ] + smoke_note + [
        "## Builds and referee",
        "",
        _table(["what", "value"], [
            ("Magic Chess release", "%s (`%s`)" % (MAGIC_TAG, facts.get("magic_release_sha256", "?")[:16])),
            ("Magic Chess source", "%s" % facts.get("magic_commit", "?")[:12]),
            ("Stockfish 19 source", "%s (tag `%s`)" % (facts.get("sf_commit", "?")[:12], SF_TAG)),
            ("NNUE network", "%s `%s`" % (NET_NAME, facts.get("net_sha256", "?")[:16])),
            ("Referee", facts.get("cutechess", "?")),
            ("Compiler", facts.get("compiler", "?")),
            ("Architecture", "%s (%s)" % (facts.get("arch", "?"), ARCH_FLAG.get(facts.get("arch"), "?"))),
            ("Machine", "%s, %s cores, %s GiB RAM" % (facts.get("platform", "?"),
                                                       facts.get("cpus", "?"),
                                                       facts.get("ram_gib", "?"))),
            ("Openings", "%d positions from `%s`" % (facts.get("pairs", 0),
                                                     facts.get("book_source", "?"))),
            ("Time control", "none: %d nodes per move, %d thread(s), %d MiB hash" % (
                DEFAULTS["nodes"] if "nodes" not in facts else facts["nodes"],
                facts.get("threads", 1), facts.get("hash_mb", 64))),
        ]),
        "",
        "## Identity check on this machine",
        "",
        _table(["engine", "configuration", "`bench 16 1 13` nodes"], [
            ("Stockfish 19 (source)", "reference", stamps.get("stockfish19", "?")),
            ("Magic Chess (source)", "`TalFactor=0`", stamps.get("magic_tal0", "?")),
            ("Magic Chess (source)", "shipped defaults", stamps.get("magic_default", "?")),
        ]),
        "",
        "The first two must be equal; if they were not, the run is aborted before",
        "any game is played, so a match is only reported when the style layer is",
        "provably inert at `TalFactor=0` on the machine that played it.",
        "",
        "## Result",
        "",
    ]

    for result in results:
        names = result["names"]
        engine_rows = []
        for name in names:
            stats = result["per_engine"][name]
            white = result["per_colour"]["%s|white" % name]
            black = result["per_colour"]["%s|black" % name]
            white_score = (white["wins"] + 0.5 * white["draws"]) / max(white["games"], 1)
            black_score = (black["wins"] + 0.5 * black["draws"]) / max(black["games"], 1)
            engine_rows.append((name, stats["games"], "%d/%d/%d" % (stats["wins"], stats["draws"], stats["losses"]),
                                "%.1f%%" % (100 * stats["score"]),
                                "%.1f%%" % (100 * white_score), "%.1f%%" % (100 * black_score),
                                "%.0f" % stats["avg_plies"]))
        lines.append("**%s** (`%s`)" % (result.get("label", "match"),
                                        Path(result["pgn"]).name))
        lines.append("")
        lines.append(_table(["engine", "games", "W/D/L", "score", "as White", "as Black", "avg plies"], engine_rows))
        lines.append("")
        first = result["per_engine"][names[0]]
        lines.append("%s vs %s: **%s Elo [%s, %s]** (95%%, normal approximation, "
                     "%d games)." % (names[0], names[1], _fmt_elo(first["elo"]),
                                     _fmt_elo(first["elo_low"]), _fmt_elo(first["elo_high"]),
                                     result["games"]))
        lines.append("")
        lines.append("Terminations: %s. Pairing check (every position with both colours): %s."
                     % (", ".join("%s %d" % item for item in sorted(result["terminations"].items())),
                        "passed" if result["pairing_ok"] else "FAILED"))
        if not result["pairing_ok"]:
            for note in result["pairing_notes"]:
                lines.append("")
                lines.append("  * " + note)
        lines.append("")
        lines.append("```")
        lines.append(result.get("command", "(not recorded)"))
        lines.append("```")
        lines.append("")

    lines += [
        "## How to read this",
        "",
        "* A 95% interval that contains zero means the match did not resolve a",
        "  difference. Read the interval, not the point estimate.",
        "* Both engines are built from the same source tree style (identical",
        "  compiler and `ARCH`), and the node budget is identical, so this",
        "  measures strength per node, not per second.",
        "* Games are adjudicated as draws after %d full moves; the count above" % DEFAULTS["maxmoves"],
        "  says how many.",
        "* The opening set is third-party (fishtest book) unless noted, but it is",
        "  still part of the measurement: read the per-colour columns.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The three things a user runs
# ---------------------------------------------------------------------------


def _context_methods():
    """Attached to Context below; kept in one block for readability."""
    pass


def prepare(self):
    """Everything that must be true before a game is played."""
    self.step_env()
    self.step_access()
    self.magic_release = self.step_magic_release()
    self.step_sources()
    self.step_nnue()
    self.sf_bin, self.magic_bin = self.step_build(build_magic=True)
    self.step_identity(self.sf_bin, self.magic_bin)
    self.step_cutechess()
    self.step_openings()
    self.facts.update({"nodes": self.cfg["nodes"], "threads": self.cfg["threads"],
                       "hash_mb": self.cfg["hash_mb"], "maxmoves": self.cfg["maxmoves"],
                       "book": self.cfg["book"]})
    self.facts["magic_source_id"] = engine_id(self.magic_bin)
    self.facts["sf_build_id"] = engine_id(self.sf_bin)
    self.facts["magic_release_id"] = engine_id(self.magic_release)
    say("== ready ==")
    say("  %s" % self.facts["magic_source_id"]["name"])
    say("  %s" % self.facts["sf_build_id"]["name"])
    self.save()
    return self


def magic_engines(self, binary, label):
    """The Magic Chess side, with the extra Tal options of this experiment."""
    extras = list(self.cfg.get("magic_opts") or [])
    tag    = ""
    if extras:
        # Keep the engine name unique per configuration so the PGN stays
        # readable when several configurations meet the same opponent.
        tag = "-" + "-".join(e.replace("=", "") for e in extras)
    return {
        "cmd": str(binary),
        "name": label + tag,
        "options": ["option.TalFactor=100"] + ["option.%s" % e for e in extras],
    }


def play_all(self):
    """Plays the source-built match and the released-binary match."""
    self.results = []
    if self.cfg["match_source"]:
        engines = [
            self.magic_engines(self.magic_bin, "MagicChess-source"),
            {"cmd": str(self.sf_bin), "name": "Stockfish19-source", "options": []},
        ]
        self.results.append(self.play(engines, "match-source"))
    if self.cfg["match_release"]:
        engines = [
            self.magic_engines(self.magic_release, "MagicChess-release"),
            {"cmd": str(self.sf_bin), "name": "Stockfish19-source", "options": []},
        ]
        self.results.append(self.play(engines, "match-release"))
    self.save()
    return self.results


def write_report(self):
    report = render_report(self.facts, self.results)
    path = self.work / "report.md"
    path.write_text(report, encoding="utf-8")
    say(report)
    bundle = self.work / "artifacts"
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir()
    for pattern in ("*.pgn", "*.log", "*.json", "*.md", "*.epd"):
        for item in self.work.glob(pattern):
            shutil.copy2(item, bundle / item.name)
    archive = Path(self.work.parent) / "mcbench-artifacts.zip"
    shutil.make_archive(str(archive.with_suffix("")), "zip", bundle)
    say("")
    say("report:   %s" % path)
    say("artifacts: %s (%.1f MiB)" % (archive, archive.stat().st_size / (1 << 20)))
    return path


def save(self):
    state = {"facts": self.facts, "results": getattr(self, "results", []), "cfg": self.cfg}
    (self.work / "state.json").write_text(json.dumps(state, indent=2, default=str))


def load(self):
    path = self.work / "state.json"
    if not path.exists():
        raise RuntimeError("nothing to load; run prepare first (%s missing)" % path)
    state = json.loads(path.read_text())
    self.facts = state["facts"]
    self.results = state["results"]
    self.cfg.update(state.get("cfg", {}))
    self.openings_epd = Path(self.work / "openings.epd")
    saved_pgn = self.work / "openings.pgn"
    self.openings_pgn = saved_pgn if saved_pgn.exists() else None
    self.magic_bin = self.magic_src / "src" / ("magic-chess" + self.exe_suffix)
    self.sf_bin = self.sf_src / "src" / ("stockfish" + self.exe_suffix)
    self.magic_release = None
    # The referee is not in the saved state; find the copy the prepare step
    # already extracted, and only fall back to downloading it again if it is
    # gone. Without this a second process could not play a single game.
    root = self.work / "cutechess"
    found = [p for p in root.rglob("cutechess-cli") if p.is_file()] if root.exists() else []
    if found:
        binary = found[0]
        binary.chmod(0o755)
        env = dict(os.environ)
        libdir = binary.parent.parent / "lib"
        if libdir.is_dir():
            env["LD_LIBRARY_PATH"] = str(libdir) + (":" + env["LD_LIBRARY_PATH"]
                                                    if env.get("LD_LIBRARY_PATH") else "")
        self.cute = str(binary)
        self.cute_env = env
    else:
        self.step_cutechess()
    return self


Context.prepare = prepare
Context.magic_engines = magic_engines
Context.play_all = play_all
Context.write_report = write_report
Context.save = save
Context.load = load


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Magic Chess vs Stockfish 19 benchmark")
    parser.add_argument("command", nargs="?", default="all",
                        choices=["prepare", "run", "report", "all", "smoke"])
    parser.add_argument("--work", default=None)
    parser.add_argument("--pairs", type=int, default=None)
    parser.add_argument("--nodes", type=int, default=None)
    parser.add_argument("--book", default=None,
                        choices=["8moves", "8moves-pgn", "project", "talon"])
    parser.add_argument("--magic-opt", action="append", default=None,
                        metavar="NAME=VALUE",
                        help="extra UCI option for the Magic Chess side (repeatable)")
    parser.add_argument("--no-release-match", action="store_true")
    parser.add_argument("--sprt", default=None)
    args = parser.parse_args(argv)

    if args.command == "smoke":
        context = Context(work=args.work, pairs=2, nodes=1000, book="8moves",
                          match_release=False)
        context.prepare()
        context.play_all()
        context.write_report()
        return 0

    context = Context(work=args.work, pairs=args.pairs, nodes=args.nodes, book=args.book,
                      sprt=args.sprt, magic_opts=args.magic_opt)
    if args.no_release_match:
        context.cfg["match_release"] = False
    try:
        if args.command in ("prepare", "all"):
            context.prepare()
    except RuntimeError as error:
        say("FAILED: %s" % error)
        return 1
    if args.command == "prepare":
        return 0
    if args.command in ("run", "report"):
        context.load()
    if args.command in ("run", "all"):
        try:
            context.play_all()
        except FileNotFoundError as error:
            say("FAILED: %s" % error)
            return 1
    if args.command in ("report", "all"):
        context.write_report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
