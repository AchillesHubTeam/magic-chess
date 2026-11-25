#!/usr/bin/env python3
"""Generate NNUE training data by self-play at a fixed node budget.

Each position is written as "FEN|MOVE|SCORE|PLY|RESULT": the position, the
move the engine played, the score its own search gave that move (converted to
Stockfish internal units, 208 per pawn, which is what the trainer's win-rate
model expects), the ply, and the game result from the side to move's point of
view. tools/binpack_writer turns those lines into the binpack file the trainer
reads.

The budget is wall-clock minutes, not a game count, because the throughput of a
self-play loop on a shared runner is not predictable to within a factor of two
and the job has to end cleanly before its timeout.
"""

import argparse
import random
import sys
import time
from pathlib import Path

import chess
import chess.engine
import chess.pgn

INTERNAL_PER_PAWN = 208


def book_lines(paths, limit):
    lines = []
    for path in paths:
        path = Path(path)
        if not path.exists():
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            while True:
                game = chess.pgn.read_game(handle)
                if game is None:
                    break
                moves = [move for move in game.mainline_moves()]
                if moves:
                    lines.append(moves)
                if len(lines) >= limit:
                    return lines
    return lines


def internal(cp):
    return max(-32000, min(32000, int(round(cp * INTERNAL_PER_PAWN / 100.0))))


def result_for(board):
    outcome = board.result(claim_draw=True)
    if outcome == "1-0":
        return 1 if board.turn == chess.WHITE else -1
    if outcome == "0-1":
        return -1 if board.turn == chess.WHITE else 1
    return 0


def play_game(engine, openings, nodes, seed, min_ply):
    rng = random.Random(seed)
    board = chess.Board()
    opening = rng.choice(openings)
    for move in opening:
        if not board.is_legal(move):
            break
        board.push(move)
    entries = []
    while not board.is_game_over(claim_draw=True) and board.ply() < 240:
        if board.is_repetition(3) or board.is_fifty_moves():
            break
        try:
            played = engine.play(board, chess.engine.Limit(nodes=nodes))
        except chess.engine.EngineTerminatedError:
            raise
        except Exception:
            break
        if played.move is None:
            break
        score = None
        info = played.info.get("score")
        if info is not None:
            cp = info.pov(board.turn).score(mate_score=10000)
            if cp is not None:
                score = internal(cp)
        if score is not None and board.ply() >= min_ply:
            entries.append((board.fen(), played.move.uci(), score, board.ply()))
        board.push(played.move)
    outcome = result_for(board)
    out = []
    for fen, move, score, ply in entries:
        out.append("%s|%s|%d|%d|%d" % (fen, move, score, ply, outcome))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", required=True)
    parser.add_argument("--minutes", type=float, default=180.0)
    parser.add_argument("--nodes", type=int, default=600)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--min-ply", type=int, default=6)
    parser.add_argument("--book", nargs="*", default=["book/talon.pgn"])
    parser.add_argument("--out", help="write here instead of stdout")
    args = parser.parse_args(argv)

    openings = book_lines(args.book, 400)
    if not openings:
        raise SystemExit("no opening lines found in %s" % " ".join(args.book))

    sink = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout
    deadline = time.time() + args.minutes * 60
    games = positions = 0
    engine = chess.engine.SimpleEngine.popen_uci(args.engine)
    engine.configure({"Threads": 1, "Hash": 32})
    try:
        while time.time() < deadline:
            lines = play_game(engine, openings, args.nodes, args.seed * 1000003 + games,
                              args.min_ply)
            games += 1
            positions += len(lines)
            for line in lines:
                sink.write(line + "\n")
            sink.flush()
            if games % 25 == 0:
                print("games %d, positions %d, %.1f min left"
                      % (games, positions, (deadline - time.time()) / 60.0),
                      file=sys.stderr, flush=True)
    finally:
        engine.quit()
        if sink is not sys.stdout:
            sink.close()
    print("done: %d games, %d positions" % (games, positions), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())