#!/usr/bin/env python3
"""Magic Chess test harness.

Drives the built engine over the UCI protocol and checks protocol handling,
NNUE loading, perft correctness, search behaviour, determinism and tactics.
Standard library only, works on Linux and Windows.
"""

import argparse
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time


class EngineError(RuntimeError):
    pass


class Engine:
    """Minimal, robust UCI engine driver."""

    def __init__(self, path, timeout=180.0):
        self.path = path
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self.lines = []
        self._q = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self):
        try:
            for line in self.proc.stdout:
                self._q.put(line.rstrip("\r\n"))
        finally:
            self._q.put(None)

    def send(self, cmd):
        self.lines.append(">>> " + cmd)
        self.proc.stdin.write(cmd + "\n")
        self.proc.stdin.flush()

    def expect(self, predicate, what, timeout=None):
        timeout = self.timeout if timeout is None else timeout
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise EngineError("timeout waiting for %s" % what)
            try:
                line = self._q.get(timeout=min(remaining, 1.0))
            except queue.Empty:
                continue
            if line is None:
                raise EngineError("engine exited while waiting for %s" % what)
            self.lines.append(line)
            if predicate(line):
                return line

    def expect_token(self, token, timeout=None):
        return self.expect(lambda l: l.strip() == token, repr(token), timeout)

    def uci(self):
        self.send("uci")
        self.expect(lambda l: l.strip() == "uciok", "uciok")

    def isready(self, timeout=120.0):
        self.send("isready")
        self.expect(lambda l: l.strip() == "readyok", "readyok", timeout)

    def setoption(self, name, value):
        self.send("setoption name %s value %s" % (name, value))

    def newgame(self):
        self.send("ucinewgame")
        self.isready()

    def position(self, fen=None, moves=None):
        if fen is None or fen == "startpos":
            cmd = "position startpos"
        else:
            cmd = "position fen " + fen
        if moves:
            cmd += " moves " + " ".join(moves)
        self.send(cmd)

    def go_perft(self, depth):
        self.send("go perft %d" % depth)
        line = self.expect(lambda l: l.startswith("Nodes searched:"), "perft result")
        return int(line.split(":", 1)[1].strip())

    def search(self, go_cmd="go depth 12", timeout=None):
        """Runs a search, returns (bestmove, info dict, all info lines)."""
        self.send(go_cmd)
        best = self.expect(lambda l: l.startswith("bestmove"), "bestmove", timeout)
        infos = [l for l in self.lines if l.startswith("info ") and " pv " in l]
        last = infos[-1] if infos else ""
        score = None
        m = re.search(r"score (cp|mate) (-?\d+)", last)
        if m:
            score = (m.group(1), int(m.group(2)))
        depth = None
        m = re.search(r"\bdepth (\d+)", last)
        if m:
            depth = int(m.group(1))
        return best.split()[1] if len(best.split()) > 1 else ""

    def quit(self):
        try:
            if self.proc.poll() is None:
                self.send("quit")
                self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()


PERFT = [
    ("startpos", "startpos", [(1, 20), (2, 400), (3, 8902), (4, 197281), (5, 4865609)]),
    ("kiwipete",
     "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
     [(1, 48), (2, 2039), (3, 97862), (4, 4085603)]),
    ("position3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
     [(1, 14), (2, 191), (3, 2812), (4, 43238), (5, 674624)]),
    ("position4", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
     [(1, 6), (2, 264), (3, 9467), (4, 422333)]),
    ("position5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
     [(1, 44), (2, 1486), (3, 62379), (4, 2103487)]),
    ("position6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P3/2NP1N2/PPPQ1PPP/R4RK1 w - - 0 10",
     [(1, 46), (2, 2079), (3, 89890), (4, 3894594)]),
]

# Regression positions: fixed-depth search results must be reproducible.
REGRESSION = [
    ("startpos", "startpos", 14),
    ("italian", "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4", 14),
    ("sicilian", "rnbqkb1r/pp2pppp/3p1n2/8/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6", 14),
    ("kings-indian", "rnbq1rk1/ppp1ppbp/3p1np1/8/2PPP3/2N2N2/PP2BPPP/R1BQK2R w KQ - 0 6", 14),
    ("endgame-rook", "8/5pk1/6p1/8/3R4/6P1/5PK1/8 w - - 0 1", 16),
    ("endgame-pawns", "8/8/2k5/8/8/2K5/4P3/8 w - - 0 1", 16),
]


def load_mates(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(";")
            out.append((parts[0].strip(), int(parts[1].strip())))
    return out


class Results:
    def __init__(self):
        self.items = []

    def add(self, name, ok, detail=""):
        self.items.append({"name": name, "ok": bool(ok), "detail": detail})
        print(("PASS  " if ok else "FAIL  ") + name + (("  :: " + detail) if detail else ""))
        return ok

    @property
    def failed(self):
        return [i for i in self.items if not i["ok"]]


def test_uci(eng, res):
    eng.uci()
    names = [l for l in eng.lines if l.startswith("id name ")]
    ok = bool(names) and "Magic Chess" in names[0]
    res.add("uci/id-name", ok, names[0] if names else "no id line")

    authors = [l for l in eng.lines if l.startswith("id author ")]
    res.add("uci/id-author", bool(authors) and "Magic Chess" in authors[0],
            authors[0] if authors else "no author line")

    opt = [l for l in eng.lines if l.startswith("option name ")]
    opt_names = {l.split()[2] for l in opt}
    required = {"Threads", "Hash", "EvalFile", "TalFactor", "TalAttack",
                "TalSacrifice", "TalSiege", "TalRoot", "TalWindow"}
    missing = required - opt_names
    res.add("uci/options", not missing,
            ("missing: " + ",".join(sorted(missing))) if missing else
            "%d options advertised" % len(opt_names))
    res.add("uci/options-count", len(opt_names) >= 10, "%d options" % len(opt_names))
    eng.isready()


def test_nnue(eng, res, net_path):
    init = [l for l in eng.lines if "NNUE evaluation using" in l]
    ok = bool(init)
    res.add("nnue/loaded", ok, init[0] if init else "no NNUE message on startup")
    if ok:
        res.add("nnue/expected-net", "nn-1a298aa575a0.nnue" in init[0], init[0])

    eng.newgame()
    eng.position("startpos")
    eng.send("eval")
    line = eng.expect(lambda l: "NNUE evaluation" in l and "(side to move" in l,
                      "eval output")
    res.add("nnue/eval-runs", True, line.strip())

    eng.send("eval")
    tal = eng.expect(lambda l: "Tal style term" in l, "tal eval output")
    res.add("magic/eval-trace", True, tal.strip())

    if net_path and os.path.exists(net_path):
        eng.setoption("EvalFile", net_path)
        eng.isready()
        eng.send("eval")
        eng.expect(lambda l: "NNUE evaluation" in l and "(side to move" in l, "eval after load")
        res.add("nnue/external-load", True, "loaded " + os.path.basename(net_path))
        eng.setoption("EvalFile", "nn-1a298aa575a0.nnue")
        eng.isready()


def test_binary_contains_net(engine_path, net_path, res):
    if not (net_path and os.path.exists(net_path) and os.path.exists(engine_path)):
        return
    with open(net_path, "rb") as f:
        head = f.read(48)
    found = False
    with open(engine_path, "rb") as f:
        chunk = f.read(4 << 20)
        tail = b""
        while chunk:
            if head[:32] in chunk or head[:32] in tail + chunk[:32]:
                found = True
                break
            tail = chunk[-32:]
            chunk = f.read(4 << 20)
    res.add("nnue/embedded-in-binary", found,
            "network bytes found in executable" if found else "network NOT embedded")


def test_perft(eng, res, slow):
    for label, fen, cases in PERFT:
        eng.newgame()
        eng.position(fen)
        for depth, expected in cases:
            if depth > 4 and not slow:
                continue
            got = eng.go_perft(depth)
            res.add("perft/%s/%d" % (label, depth), got == expected,
                    "%d (expected %d)" % (got, expected))


def test_search(eng, res):
    eng.newgame()
    eng.setoption("Threads", 1)
    eng.setoption("Hash", 32)
    eng.isready()
    eng.position("startpos")
    best = eng.search("go depth 12")
    res.add("search/depth", bool(re.match(r"^[a-h][1-8][a-h][1-8][qrbn]?$", best)), best)

    eng.position("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
    best = eng.search("go depth 8")
    res.add("search/finds-mate-in-1", best.startswith("f3f7"), best)

    eng.newgame()
    eng.setoption("Threads", 4)
    eng.setoption("Hash", 64)
    eng.isready()
    eng.position("rnbqkb1r/pp2pppp/3p1n2/8/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6")
    best = eng.search("go movetime 300")
    res.add("search/multithreaded", bool(best), best)
    eng.setoption("Threads", 1)


def test_bench(eng, res):
    def bench(cmd):
        eng.send(cmd)
        line = eng.expect(lambda l: l.startswith("Nodes searched"), "bench result", timeout=600)
        return int(line.split(":", 1)[1].strip())

    eng.newgame()
    eng.setoption("TalFactor", 100)
    eng.isready()
    n1 = bench("bench 16 1 11")
    n2 = bench("bench 16 1 11")
    res.add("bench/deterministic", n1 == n2, "%d vs %d" % (n1, n2))
    res.add("bench/nodes", n1 > 100000, str(n1))

    eng.setoption("TalFactor", 0)
    eng.isready()
    n0 = bench("bench 16 1 11")
    res.add("bench/tal-zero-differs", n0 != n1,
            "TalFactor=0 %d nodes, TalFactor=100 %d nodes" % (n0, n1))
    eng.setoption("TalFactor", 100)
    eng.isready()
    return n1


def test_mates(eng, res, mates):
    if not mates:
        return
    eng.newgame()
    for i, (fen, distance) in enumerate(mates):
        eng.position(fen)
        eng.send("go depth %d" % (6 + 2 * distance))
        best = eng.expect(lambda l: l.startswith("bestmove"), "bestmove")
        infos = [l for l in eng.lines if l.startswith("info ") and " score mate " in l]
        found = False
        if infos:
            m = re.search(r"score mate (-?\d+)", infos[-1])
            if m:
                found = int(m.group(1)) == distance
        res.add("mate/%d" % i, found,
                "%s :: %s" % (fen.split()[0:2], infos[-1] if infos else "no mate score"))


def test_regression(eng, res, record_path, update):
    eng.newgame()
    eng.setoption("Threads", 1)
    eng.setoption("Hash", 32)
    eng.isready()
    eng.setoption("TalFactor", 100)
    eng.isready()

    current = {}
    for label, fen, depth in REGRESSION:
        eng.position(fen)
        eng.send("go depth %d" % depth)
        eng.expect(lambda l: l.startswith("bestmove"), "bestmove", timeout=300)
        infos = [l for l in eng.lines if l.startswith("info ") and " pv " in l and " score " in l]
        best = [l for l in eng.lines if l.startswith("bestmove")][-1].split()[1]
        score = ""
        if infos:
            m = re.search(r"score (cp|mate) (-?\d+)", infos[-1])
            if m:
                score = m.group(1) + " " + m.group(2)
        current[label] = {"fen": fen, "depth": depth, "bestmove": best, "score": score}

    if update or not os.path.exists(record_path):
        with open(record_path, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2, sort_keys=True)
            f.write("\n")
        res.add("regression/record", True, "wrote " + record_path)
        return

    with open(record_path, "r", encoding="utf-8") as f:
        expected = json.load(f)

    bad = []
    for label, exp in expected.items():
        got = current.get(label)
        if got is None:
            bad.append("%s missing" % label)
        elif got["bestmove"] != exp["bestmove"] or got["score"] != exp["score"]:
            bad.append("%s: expected %s %s, got %s %s"
                       % (label, exp["bestmove"], exp["score"], got["bestmove"], got["score"]))
    res.add("regression/stable", not bad, "; ".join(bad) if bad else "%d positions" % len(expected))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--net", default=None)
    ap.add_argument("--mates", default=None)
    ap.add_argument("--regression", default=None)
    ap.add_argument("--update-regression", action="store_true")
    ap.add_argument("--slow", action="store_true", help="run the deeper perft cases")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    res = Results()
    eng = Engine(args.engine)
    try:
        test_uci(eng, res)
        test_nnue(eng, res, args.net)
        test_binary_contains_net(args.engine, args.net, res)
        test_perft(eng, res, args.slow)
        test_search(eng, res)
        nodes = test_bench(eng, res)
        mates = load_mates(args.mates) if args.mates else []
        test_mates(eng, res, mates)
        if args.regression:
            test_regression(eng, res, args.regression, args.update_regression)
    except EngineError as exc:
        res.add("harness", False, str(exc))
        print("---- last engine output ----")
        for l in eng.lines[-40:]:
            print(l)
    finally:
        eng.quit()

    summary = {
        "engine": args.engine,
        "passed": len(res.items) - len(res.failed),
        "failed": len(res.failed),
        "tests": res.items,
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
    print("\n%d passed, %d failed" % (summary["passed"], summary["failed"]))
    return 1 if res.failed else 0


if __name__ == "__main__":
    sys.exit(main())