#!/usr/bin/env python3
"""Magic Chess test harness.

Drives the built engine over the UCI protocol and checks protocol handling,
NNUE loading, perft correctness, search behaviour, determinism and tactics.
Standard library only, works on Linux and Windows.
"""

import argparse
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "scripts"))

import ucilib  # noqa: E402  (needs the path above)

EngineError = ucilib.EngineError
Engine = ucilib.Engine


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
    # A mixed middlegame, not one of the published positions above. Its counts
    # were produced by an independent implementation (python-chess) and are used
    # here as a move-generation oracle.
    ("mixed-middlegame", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P3/2NP1N2/PPPQ1PPP/R4RK1 w - - 0 10",
     [(1, 45), (2, 1764), (3, 76031), (4, 2854377)]),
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
                "TalSacrifice", "TalSiege", "TalRoot", "TalWindow", "TalGuard",
                "TalOrder", "TalTrap", "TalDepth", "TalTrace"}
    missing = required - opt_names
    res.add("uci/options", not missing,
            ("missing: " + ",".join(sorted(missing))) if missing else
            "%d options advertised" % len(opt_names))
    res.add("uci/options-count", len(opt_names) >= 10, "%d options" % len(opt_names))
    eng.isready()


def test_nnue(eng, res, net_path):
    eng.newgame()
    eng.position("startpos")
    eng.send("eval")
    line = eng.expect(lambda l: "NNUE evaluation" in l and "(side to move" in l,
                      "eval output")
    res.add("nnue/eval-runs", True, line.strip())

    # The engine names the network it loaded when it verifies it, which the
    # eval command triggers; it is not printed at start-up or on isready.
    init = [l for l in eng.lines if "NNUE evaluation using" in l]
    ok = bool(init)
    res.add("nnue/loaded", ok, init[0].strip() if init else "no NNUE report line")
    if ok:
        res.add("nnue/expected-net", "nn-1a298aa575a0.nnue" in init[0], init[0].strip())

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
    best, info = eng.search("go depth 12")
    res.add("search/depth", bool(re.match(r"^[a-h][1-8][a-h][1-8][qrbn]?$", best)), best)
    res.add("search/info", "score cp" in info or "score mate" in info, info[-120:])

    eng.position("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
    best, _ = eng.search("go depth 8")
    res.add("search/finds-mate-in-1", best.startswith("f3f7"), best)

    eng.newgame()
    eng.setoption("Threads", 4)
    eng.setoption("Hash", 64)
    eng.isready()
    eng.position("rnbqkb1r/pp2pppp/3p1n2/8/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6")
    best, _ = eng.search("go movetime 300")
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

    # The new root/ordering hooks must be inert when the style layer is off,
    # so TalFactor=0 stays bit-for-bit Stockfish 19 even with them enabled.
    eng.setoption("TalOrder", 100)
    eng.setoption("TalTrap", 100)
    eng.isready()
    n0b = bench("bench 16 1 11")
    res.add("bench/tal-zero-hooks-inert", n0b == n0,
            "hooks on, TalFactor=0: %d vs %d" % (n0b, n0))

    # And they must actually change the search when the style layer is on.
    eng.setoption("TalFactor", 100)
    eng.setoption("TalOrder", 0)
    eng.setoption("TalTrap", 0)
    eng.isready()
    n2 = bench("bench 16 1 11")
    res.add("bench/tal-defaults-restored", n2 == n1, "%d vs %d" % (n2, n1))
    eng.setoption("TalOrder", 100)
    eng.isready()
    n3 = bench("bench 16 1 11")
    res.add("bench/tal-order-active", n3 != n1, "TalOrder=100 %d vs %d" % (n3, n1))
    eng.setoption("TalOrder", 0)
    eng.setoption("TalTrap", 100)
    # The root tie-break runs once, after the iteration loop, and only reorders
    # moves the search already rates as equal: it may change the move it plays,
    # never how much it searched. That is what keeps the identity gate exact,
    # so the bench total must be unchanged here and the move test below proves
    # the tie-break is wired up.
    eng.setoption("TalWindow", 50)
    eng.isready()
    n4 = bench("bench 16 1 11")
    res.add("bench/tal-trap-inert", n4 == n1, "TalTrap=100 %d vs %d" % (n4, n1))
    eng.setoption("TalWindow", 12)
    eng.setoption("TalTrap", 0)
    eng.isready()
    return n1


def test_tal_root(eng, res):
    """The root policy must be reachable and must actually choose a move.

    Its own trace line is the observable: a bench total cannot show it, because
    the tie-break runs after the search and only reorders equal-scoring moves.
    """
    # Found by scanning the 18 book lines for a position where both tie-breaks
    # actually pick a different move: on most positions the search's best move is
    # also the most aggressive one, and then there is nothing to choose. A test
    # that asserts a pick on an arbitrary position would be flaky by design.
    FEN = "rnb1kb1r/pp2pppp/2p2n2/q7/3P4/2N2N2/PPP2PPP/R1BQKB1R w KQkq - 0 6"

    def trace_lines():
        return [l for l in eng.lines if l.startswith("info string tal ")]

    eng.newgame()
    for name, value in (("Threads", 1), ("Hash", 32), ("TalFactor", 100),
                        ("TalWindow", 50), ("TalTrace", "true"), ("TalRoot", 100),
                        ("TalTrap", 100), ("TalDepth", 3)):
        eng.setoption(name, value)
    eng.isready()
    eng.position(FEN)
    eng.search("go depth 10")
    lines = trace_lines()
    res.add("tal/trace-line", bool(lines), lines[-1] if lines else "no tal trace line")

    cand = root = trap = None
    if lines:
        m = re.search(r"cand (\d+) root (\d+) trap (\d+)", lines[-1])
        if m:
            cand, root, trap = (int(g) for g in m.groups())
    res.add("tal/root-window", bool(cand) and cand >= 2, "cand=%s" % cand)
    res.add("tal/tie-break-picks", bool(root) and bool(trap), "root=%s trap=%s" % (root, trap))

    # Off by default: a normal search must stay quiet.
    eng.setoption("TalTrace", "false")
    for name in ("TalRoot", "TalTrap"):
        eng.setoption(name, 0)
    eng.setoption("TalWindow", 12)
    eng.isready()
    before = len(trace_lines())
    eng.position(FEN)
    eng.search("go depth 8")
    res.add("tal/trace-off", len(trace_lines()) == before, "%d new lines" % (len(trace_lines()) - before))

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
        test_tal_root(eng, res)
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