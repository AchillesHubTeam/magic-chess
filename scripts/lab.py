#!/usr/bin/env python3
"""Quick style experiments: one build, a few configurations, a few games.

The full benchmark (notebooks/mcbench.py) answers "how strong is this?", which
needs hundreds of games and tens of minutes. This script answers the cheaper
question "does this knob change anything, and does it look broken?", which
needs a handful of games per configuration. It reuses mcbench's prepared
workspace (both engines, the network, cutechess, the opening set), so a run is
one build plus N short matches.

Configurations are named so the workflow and the report agree on what was
played; every option is a Tal* UCI option of the engine.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
sys.path.insert(0, str(ROOT / "scripts"))

import chess
import chess.pgn
import mcbench
from showcase import review

CONFIGS = {
    "base": [],
    "order": ["TalOrder=100"],
    "root": ["TalRoot=100", "TalWindow=50"],
    "trap": ["TalTrap=100", "TalWindow=50"],
    "both": ["TalOrder=100", "TalTrap=100", "TalWindow=50"],
}


def style(pgn_path, needle):
    """Average style per game, plus the score, read from the PGN."""
    checks = zone = major = minor = plies = games = 0
    score = 0.0
    with open(pgn_path, encoding="utf-8", errors="replace") as handle:
        while True:
            game = chess.pgn.read_game(handle)
            if game is None:
                break
            info = review(game, needle)
            if info is None:
                continue
            games += 1
            checks += info["checks"]
            zone += info["zone_moves"]
            major += info["major"]
            minor += info["minor"]
            plies += info["plies"]
            result = game.headers.get("Result", "*")
            if result == "1/2-1/2":
                score += 0.5
            elif result == "1-0":
                score += 1.0 if info["colour"] == chess.WHITE else 0.0
            elif result == "0-1":
                score += 1.0 if info["colour"] == chess.BLACK else 0.0
    if not games:
        return None
    return {
        "games": games,
        "score": score / games,
        "checks": checks / games,
        "zone": zone / games,
        "major": major / games,
        "minor": minor / games,
        "plies": plies / games,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", default=os.environ.get("WORK", ".mcbench"))
    parser.add_argument("--pairs", type=int, default=25)
    parser.add_argument("--nodes", type=int, default=3000)
    parser.add_argument("--book", default="8moves")
    parser.add_argument("--configs", default="base,order,root,trap,both")
    args = parser.parse_args(argv)

    unknown = [t for t in args.configs.split(",") if t.strip() and t.strip() not in CONFIGS]
    if unknown:
        parser.error("unknown config(s): %s (known: %s)"
                     % (", ".join(unknown), ", ".join(sorted(CONFIGS))))

    context = mcbench.Context(work=args.work, pairs=args.pairs, nodes=args.nodes,
                              book=args.book)
    context.cfg["match_release"] = False

    state = Path(args.work) / "mcbench" / "state.json"
    if state.exists():
        context.load()
        context.cfg["pairs"] = args.pairs
        context.cfg["nodes"] = args.nodes
        context.facts["pairs"] = args.pairs
    else:
        context.prepare()

    rows = []
    for tag in [t.strip() for t in args.configs.split(",") if t.strip()]:
        opts = CONFIGS[tag]
        context.cfg["magic_opts"] = opts
        engine = context.magic_engines(context.magic_bin, "MagicChess-lab")
        opponent = {"cmd": str(context.sf_bin), "name": "Stockfish19-source", "options": []}
        label = "lab-" + tag
        try:
            context.play([engine, opponent], label)
        except Exception as error:  # one bad configuration must not stop the lab
            print("FAILED %s: %s" % (tag, error))
            rows.append((tag, opts, None, None))
            continue
        rows.append((tag, opts, None, style(context.work / (label + ".pgn"), engine["name"])))

    report = ["# Style lab: %d pairs, %d nodes per move" % (args.pairs, args.nodes),
              "",
              "| configuration | options | games | score | checks/game | zone moves/game "
              "| minor sacs/game | major sacs/game | plies/game |",
              "|---|---|---|---|---|---|---|---|---|"]
    for tag, opts, _result, stats in rows:
        if stats is None:
            report.append("| %s | %s | failed | | | | | | |" % (tag, " ".join(opts) or "-"))
            continue
        report.append("| %s | %s | %d | %.1f%% | %.2f | %.2f | %.2f | %.2f | %.1f |"
                      % (tag, " ".join(opts) or "-", stats["games"], 100 * stats["score"],
                         stats["checks"], stats["zone"], stats["minor"], stats["major"],
                         stats["plies"]))
    text = "\n".join(report) + "\n"
    out = Path(context.work) / "lab.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print("written to %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())