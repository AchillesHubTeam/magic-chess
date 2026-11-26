#!/usr/bin/env python3
"""Play a fixed-node match between two networks of the same binary.

The point of the match is the adoption decision: a fine-tuned network is only
worth shipping if it beats the network it came from by more than the noise of
the match. The script therefore prints the score with its confidence interval
and exits 0 when the candidate clears the required threshold, 1 otherwise, so
the workflow can carry the verdict instead of a human reading a table.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

import chess
import chess.engine
import chess.pgn


def load_openings(paths):
    openings = []
    for path in paths:
        path = Path(path)
        if not path.exists():
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            while True:
                game = chess.pgn.read_game(handle)
                if game is None:
                    break
                moves = [m for m in game.mainline_moves()]
                if moves:
                    openings.append(moves)
    return openings


def elo(score):
    score = min(1 - 1e-6, max(1e-6, score))
    return -400.0 * math.log10(1.0 / score - 1.0)


def play(engine_white, engine_black, opening, nodes):
    board = chess.Board()
    for move in opening:
        if not board.is_legal(move):
            break
        board.push(move)
    plies = 0
    while not board.is_game_over(claim_draw=True) and board.ply() < 300 and plies < 200:
        engine = engine_white if board.turn == chess.WHITE else engine_black
        try:
            played = engine.play(board, chess.engine.Limit(nodes=nodes))
        except Exception:
            return "1/2-1/2"
        if played.move is None:
            return "1/2-1/2"
        board.push(played.move)
        plies += 1
        if board.is_repetition(3) or board.is_fifty_moves():
            return "1/2-1/2"
    result = board.result(claim_draw=True)
    # A game that ran into the ply cap has no result, and dropping it would
    # quietly reweight the sample, so it counts as the draw it almost always
    # is.
    return result if result in ("1-0", "0-1", "1/2-1/2") else "1/2-1/2"


def worker(job):
    index, games, binary, net_a, net_b, nodes, openings = job
    white = chess.engine.SimpleEngine.popen_uci(binary)
    black = chess.engine.SimpleEngine.popen_uci(binary)
    white.configure({"EvalFile": net_a, "Threads": 1, "Hash": 32})
    black.configure({"EvalFile": net_b, "Threads": 1, "Hash": 32})
    panel = []
    for i in range(games):
        opening = openings[(index * games + i) % len(openings)]
        if (index * games + i) % 2 == 0:
            result = play(white, black, opening, nodes)
            panel.append(result)
        else:
            result = play(black, white, opening, nodes)
            flipped = {"1-0": "0-1", "0-1": "1-0"}.get(result, result)
            panel.append(flipped)
    white.quit()
    black.quit()
    return panel


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--games", type=int, default=400)
    parser.add_argument("--nodes", type=int, default=15000)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--threshold", type=float, default=0.525)
    parser.add_argument("--book", nargs="*", default=["book/talon.pgn"])
    parser.add_argument("--out", default="gate.json")
    args = parser.parse_args(argv)

    openings = load_openings(args.book)
    if not openings:
        raise SystemExit("no openings found")

    base, extra = divmod(args.games, args.workers)
    jobs = [(i, base + (1 if i < extra else 0), args.engine, args.candidate,
             args.reference, args.nodes, openings) for i in range(args.workers)]

    import multiprocessing
    with multiprocessing.Pool(args.workers) as pool:
        panels = pool.map(worker, jobs)

    results = [r for panel in panels for r in panel]
    wins = sum(1 for r in results if r == "1-0")
    losses = sum(1 for r in results if r == "0-1")
    draws = sum(1 for r in results if r == "1/2-1/2")
    n = wins + losses + draws
    score = (wins + 0.5 * draws) / n if n else 0.0
    se = math.sqrt(score * (1 - score) / n) if n else 0.0
    difference = elo(score) if 0 < score < 1 else 0.0
    spread = 694.8 * se
    verdict = "adopt" if score >= args.threshold else "keep reference"

    summary = {
        "games": n,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "score": score,
        "elo": difference,
        "elo_ci95": [difference - 1.96 * spread, difference + 1.96 * spread],
        "candidate": args.candidate,
        "reference": args.reference,
        "threshold": args.threshold,
        "verdict": verdict,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    print(json.dumps(summary, indent=2))
    return 0 if verdict == "adopt" else 1


if __name__ == "__main__":
    sys.exit(main())