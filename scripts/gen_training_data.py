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

# The search budget of each move is spread over this range. Widening it buys
# diversity, not strength: the labels stay honest because every score still
# comes from the search that produced its move.
BudgetLow = 0.75
BudgetHigh = 1.25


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


def outcome_from(result, turn):
    """Game result from the point of view of the side to move here.

    The trainer stores one entry per position and expects the result of that
    position's side to move, so the sign flips every ply: the trainer's own
    header states the invariant `lhs.result == -rhs.result` for consecutive
    plies. Writing one result per game instead labels half the positions with
    the wrong sign and teaches the network the opposite of the truth.
    """
    if result == "1-0":
        return 1 if turn == chess.WHITE else -1
    if result == "0-1":
        return -1 if turn == chess.WHITE else 1
    return 0


def search(engine, board, nodes):
    """Return (move, score) from one fixed-node search.

    The score has to come from the same search as the move, and python-chess
    only guarantees that through analyse(): the info dictionary attached to a
    play() result is whatever the engine happened to send last, which for a
    shallow search can be a line without a score at all.
    """
    infos = engine.analyse(board, chess.engine.Limit(nodes=nodes))
    if isinstance(infos, dict):
        infos = [infos]
    info = infos[0] if infos else {}
    pv = info.get("pv") or []
    move = pv[0] if pv else None
    score = info.get("score")
    if move is None:
        played = engine.play(board, chess.engine.Limit(nodes=nodes))
        move = played.move
        score = played.info.get("score")
    return move, score


def check_labels(lines):
    """Fail loudly when consecutive positions do not alternate their result.

    A game is written ply by ply, so a decisive game must flip the sign of the
    result at every step and a draw must stay at zero. This is the cheapest
    check that catches a result written once per game instead of per position.
    """
    previous = None
    for line in lines:
        parts = line.split("|")
        ply, result = int(parts[3]), int(parts[4])
        if previous is not None and ply == previous[0] + 1:
            if result != -previous[1]:
                raise SystemExit("labels do not alternate at ply %d: %d after %d"
                                 % (ply, result, previous[1]))
        previous = (ply, result)


def play_game(engine, openings, nodes, seed, min_ply, seen=None):
    """One game, with a randomised search budget on every move.

    A fixed node budget makes the engine deterministic, so the same opening
    always produced byte-identical play: with four hundred book lines and
    eight thousand games, each line was replayed about twenty times and the
    "four million positions" were really two hundred thousand positions
    copied twenty times. Training on that memorises instead of generalising,
    which is exactly what the gate showed. Jittering the budget per move
    makes every repetition a different game, and the signature check below
    drops any game that still comes out identical.
    """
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
        budget = max(200, int(nodes * rng.uniform(BudgetLow, BudgetHigh)))
        move, score = search(engine, board, budget)
        if move is None:
            break
        cp = None
        if score is not None:
            cp = score.pov(board.turn).score(mate_score=10000)
        if cp is not None and board.ply() >= min_ply:
            entries.append((board.fen(), move.uci(), internal(cp), board.ply(),
                            board.turn))
        board.push(move)
    if seen is not None:
        signature = hash(tuple(entries))
        if signature in seen:
            return []
        seen.add(signature)
    result = board.result(claim_draw=True)
    out = []
    for fen, move, score, ply, turn in entries:
        out.append("%s|%s|%d|%d|%d"
                   % (fen, move, score, ply, outcome_from(result, turn)))
    check_labels(out)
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
    games = positions = dropped = 0
    seen = set()
    engine = chess.engine.SimpleEngine.popen_uci(args.engine)
    engine.configure({"Threads": 1, "Hash": 32})
    try:
        while time.time() < deadline:
            lines = play_game(engine, openings, args.nodes, args.seed * 1000003 + games,
                              args.min_ply, seen)
            games += 1
            if not lines:
                dropped += 1
                continue
            positions += len(lines)
            for line in lines:
                sink.write(line + "\n")
            sink.flush()
            if games == 1 and lines:
                print("sample: %s" % lines[0], file=sys.stderr, flush=True)
            if games >= 3 and positions == 0:
                raise SystemExit("no positions recorded from %d games; the"
                                 " engine is not reporting scores" % games)
            if games % 25 == 0:
                print("games %d, positions %d, %.1f min left"
                      % (games, positions, (deadline - time.time()) / 60.0),
                      file=sys.stderr, flush=True)
    finally:
        engine.quit()
        if sink is not sys.stdout:
            sink.close()
    print("done: %d games, %d positions, %d duplicate games dropped"
          % (games, positions, dropped), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())