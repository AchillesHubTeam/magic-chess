#!/usr/bin/env python3
"""Run a reproducible engine match and report Elo with a confidence interval.

Games are played with a fixed node (or depth / time) budget per move so that
the comparison measures search and evaluation quality rather than the speed of
the machine or the accuracy of a time manager. Every opening is played twice,
once with each colour assignment, from a small built-in set of mainline
openings. Games are played to a real finish: mate, stalemate, insufficient
material, the fifty-move rule or threefold repetition.

Requires python-chess (test-only dependency, never linked into the engine).
"""

import argparse
import json
import math
import os
import random
import sys
import threading
import traceback

import chess
import chess.pgn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ucilib  # noqa: E402

# A small, balanced set of mainlines. Playing from real openings avoids the
# opening-book randomness that makes engine matches hard to reproduce.
OPENINGS = [
    ("Ruy Lopez", ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"]),
    ("Italian", ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]),
    ("Sicilian Najdorf",
     ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "a7a6"]),
    ("Kings Indian", ["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "f8g7", "e2e4", "d7d6"]),
    ("French", ["e2e4", "e7e6", "d2d4", "d7d5", "b1c3", "g8f6"]),
    ("Caro-Kann", ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3", "d5e4", "c3e4", "c8f5"]),
    ("Queens Gambit", ["d2d4", "d7d5", "c2c4", "e7e6", "b1c3", "g8f6"]),
    ("Slav", ["d2d4", "d7d5", "c2c4", "c7c6", "g1f3", "g8f6"]),
    ("English", ["c2c4", "e7e5", "b1c3", "g8f6", "g2g3", "d7d5"]),
    ("Reti", ["g1f3", "d7d5", "c2c4", "e7e6", "g2g3", "g8f6"]),
    ("Dutch", ["d2d4", "f7f5", "g2g3", "g8f6", "f1g2", "e7e6"]),
    ("Nimzo-Indian", ["d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4"]),
]


def opening_fen(moves):
    board = chess.Board()
    for move in moves:
        board.push_uci(move)
    return board.fen()


def go_command(kind, amount):
    if kind == "nodes":
        return "go nodes %d" % amount
    if kind == "depth":
        return "go depth %d" % amount
    if kind == "movetime":
        return "go movetime %d" % amount
    raise SystemExit("unknown budget kind: %s" % kind)


def elo_from_score(score, games):
    """Score (0..1) -> Elo difference, with a 95% interval from the binomial SE."""
    if games <= 0:
        return 0.0, 0.0, 0.0
    p = min(max(score, 1e-6), 1 - 1e-6)
    elo = -400.0 * math.log10(1.0 / p - 1.0)
    se = math.sqrt(max(p * (1 - p), 1e-12) / games)
    lo = min(max(p - 1.96 * se, 1e-6), 1 - 1e-6)
    hi = min(max(p + 1.96 * se, 1e-6), 1 - 1e-6)
    return elo, -400.0 * math.log10(1.0 / hi - 1.0), -400.0 * math.log10(1.0 / lo - 1.0)


def play_game(engines, game, budget, go_kind, amount, max_moves, pgn_path):
    """Plays one game. engines is {colour: (Engine, name)}; returns a record."""
    label, fen = game["opening"], game["fen"]
    board = chess.Board(fen)
    start_fen = fen
    moves = []
    abort = None
    max_plies = max_moves * 2

    try:
        while not board.is_game_over(claim_draw=True) and len(moves) < max_plies:
            colour = chess.WHITE if board.turn == chess.WHITE else chess.BLACK
            engine = engines[colour]
            uci = engine.bestmove(start_fen, moves, go_command(go_kind, amount), timeout=budget)
            try:
                move = chess.Move.from_uci(uci)
            except ValueError:
                move = None
            if move is None or move not in board.legal_moves:
                abort = "illegal move %r from %s" % (uci, engines[colour].path)
                break
            board.push(move)
            moves.append(uci)
    except ucilib.EngineError as exc:
        abort = str(exc)

    if abort:
        result = "0-1" if board.turn == chess.WHITE else "1-0"
    elif board.is_game_over(claim_draw=True):
        result = board.result(claim_draw=True)
    else:
        result = "1/2-1/2"

    game_pgn = chess.pgn.Game.from_board(board)
    game_pgn.headers["Event"] = "Magic Chess test match"
    game_pgn.headers["Site"] = "GitHub Actions"
    game_pgn.headers["Date"] = "????.??.??"
    game_pgn.headers["Round"] = str(game["index"])
    game_pgn.headers["White"] = game["white"]
    game_pgn.headers["Black"] = game["black"]
    game_pgn.headers["Result"] = result
    game_pgn.headers["Opening"] = label
    if abort:
        game_pgn.headers["Termination"] = "illegal move: " + abort
    with open(pgn_path, "a", encoding="utf-8") as out:
        out.write(str(game_pgn) + "\n\n")

    return {
        "index": game["index"],
        "opening": label,
        "white": game["white"],
        "black": game["black"],
        "result": result,
        "plies": len(moves),
        "abort": abort,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a-cmd", required=True)
    ap.add_argument("--a-name", default="A")
    ap.add_argument("--a-opt", action="append", default=[])
    ap.add_argument("--b-cmd", required=True)
    ap.add_argument("--b-name", default="B")
    ap.add_argument("--b-opt", action="append", default=[])
    ap.add_argument("--rounds", type=int, default=50, help="each round is two games")
    ap.add_argument("--nodes", type=int, default=0)
    ap.add_argument("--depth", type=int, default=0)
    ap.add_argument("--movetime", type=int, default=0)
    ap.add_argument("--max-moves", type=int, default=250)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--seed", type=int, default=20240101)
    ap.add_argument("--pgn", default="match.pgn")
    ap.add_argument("--json", default="match.json")
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    if args.nodes:
        go_kind, amount = "nodes", args.nodes
    elif args.depth:
        go_kind, amount = "depth", args.depth
    elif args.movetime:
        go_kind, amount = "movetime", args.movetime
    else:
        raise SystemExit("one of --nodes/--depth/--movetime is required")

    def parse_opts(items):
        opts = {}
        for item in items:
            name, _, value = item.partition("=")
            opts[name.strip()] = value.strip()
        return opts

    a_opts, b_opts = parse_opts(args.a_opt), parse_opts(args.b_opt)

    rng = random.Random(args.seed)
    order = list(range(len(OPENINGS)))
    rng.shuffle(order)

    games = []
    for round_index in range(args.rounds):
        label, moves = OPENINGS[order[round_index % len(order)]]
        fen = opening_fen(moves)
        games.append({"index": len(games) + 1, "opening": label, "fen": fen,
                      "white": args.a_name, "black": args.b_name})
        games.append({"index": len(games) + 1, "opening": label, "fen": fen,
                      "white": args.b_name, "black": args.a_name})

    if os.path.exists(args.pgn):
        os.remove(args.pgn)

    chunk_size = max(1, math.ceil(len(games) / max(1, args.concurrency)))
    chunks = [games[i:i + chunk_size] for i in range(0, len(games), chunk_size)]
    records = []
    errors = []
    lock = threading.Lock()
    budget = 600.0

    def worker(chunk, number):
        pgn_path = args.pgn + ".part%d" % number
        if os.path.exists(pgn_path):
            os.remove(pgn_path)
        engines_a = ucilib.Engine(args.a_cmd)
        engines_b = ucilib.Engine(args.b_cmd)
        try:
            for engine, opts in ((engines_a, a_opts), (engines_b, b_opts)):
                engine.uci()
                engine.apply_options(opts)
                engine.isready()
            local = []
            for game in chunk:
                engines_a.newgame()
                engines_b.newgame()
                pair = {chess.WHITE: engines_a, chess.BLACK: engines_b}
                if game["white"] == args.b_name:
                    pair = {chess.WHITE: engines_b, chess.BLACK: engines_a}
                record = play_game(pair, game, budget, go_kind, amount,
                                   args.max_moves, pgn_path)
                local.append(record)
                print("[%d/%d] %s: %s-%s %s in %d plies"
                      % (record["index"], len(games), record["opening"],
                         record["white"], record["black"], record["result"],
                         record["plies"]), flush=True)
            with lock:
                records.extend(local)
        except Exception:
            with lock:
                errors.append(traceback.format_exc())
        finally:
            engines_a.quit()
            engines_b.quit()

    threads = [threading.Thread(target=worker, args=(chunk, n))
               for n, chunk in enumerate(chunks)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with open(args.pgn, "wb") as merged:
        for number in range(len(chunks)):
            part = args.pgn + ".part%d" % number
            if os.path.exists(part):
                with open(part, "rb") as f:
                    merged.write(f.read())
                os.remove(part)

    wins = draws = losses = 0
    aborts = []
    for record in records:
        if record["abort"]:
            aborts.append(record)
        a_is_white = record["white"] == args.a_name
        if record["result"] == "1/2-1/2":
            draws += 1
        elif (record["result"] == "1-0") == a_is_white:
            wins += 1
        else:
            losses += 1

    played = wins + draws + losses
    points = wins + 0.5 * draws
    score = points / played if played else 0.0
    elo, lo, hi = elo_from_score(score, played)

    summary = {
        "a": args.a_name,
        "b": args.b_name,
        "games": played,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "score": score,
        "elo": elo,
        "elo_low": lo,
        "elo_high": hi,
        "budget": {"kind": go_kind, "amount": amount},
        "max_moves": args.max_moves,
        "aborts": len(aborts),
        "errors": errors,
        "pgn": args.pgn,
        "games_detail": sorted(records, key=lambda r: r["index"]),
    }
    with open(args.json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("")
    print("%s vs %s at %s %d: +%d =%d -%d  (%.1f%%)"
          % (args.a_name, args.b_name, go_kind, amount, wins, draws, losses,
             100.0 * score))
    print("Elo %+.1f [%+.1f, %+.1f] over %d games" % (elo, lo, hi, played))

    if args.log:
        with open(args.log, "w", encoding="utf-8") as f:
            f.write(json.dumps(summary, indent=2))

    if aborts or errors:
        print("ERROR: %d aborted games, %d worker errors" % (len(aborts), len(errors)))
        for err in errors:
            print(err)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())