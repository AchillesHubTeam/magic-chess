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

# A balanced set of mainlines, each played once from each side. Playing from a
# real opening avoids the opening-book randomness that makes engine matches
# hard to reproduce. Every line is validated by python-chess in CI, and the
# set is long enough that a normal match never repeats a position.
OPENINGS = [
    ("Ruy Lopez, Morphy", ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"]),
    ("Ruy Lopez, Berlin", ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "g8f6"]),
    ("Ruy Lopez, Closed", ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6", "e1g1", "f8e7"]),
    ("Italian, Giuoco Piano", ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3", "g8f6"]),
    ("Two Knights", ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "f3g5", "d7d5", "e4d5", "c6a5"]),
    ("Scotch", ["e2e4", "e7e5", "g1f3", "b8c6", "d2d4", "e5d4", "f3d4", "f8c5"]),
    ("Petrov", ["e2e4", "e7e5", "g1f3", "g8f6", "f3e5", "d7d6", "e5f3", "f6e4"]),
    ("Philidor", ["e2e4", "e7e5", "g1f3", "d7d6", "d2d4", "g8f6"]),
    ("Four Knights", ["e2e4", "e7e5", "g1f3", "b8c6", "b1c3", "g8f6", "f1b5", "f8b4"]),
    ("Vienna", ["e2e4", "e7e5", "b1c3", "g8f6", "f2f4", "d7d5", "f4e5", "f6e4"]),
    ("King's Gambit", ["e2e4", "e7e5", "f2f4", "e5f4", "g1f3", "g7g5", "h2h4", "g5g4"]),
    ("Sicilian, Najdorf", ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "a7a6"]),
    ("Sicilian, Dragon", ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "g7g6", "c1e3", "f8g7"]),
    ("Sicilian, Scheveningen", ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "e7e6"]),
    ("Sicilian, Sveshnikov", ["e2e4", "c7c5", "g1f3", "b8c6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "e7e5"]),
    ("Sicilian, Classical", ["e2e4", "c7c5", "g1f3", "b8c6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "d7d6", "c1g5"]),
    ("Sicilian, Alapin", ["e2e4", "c7c5", "c2c3", "g8f6", "e4e5", "f6d5", "d2d4"]),
    ("Sicilian, Taimanov", ["e2e4", "c7c5", "g1f3", "e7e6", "d2d4", "c5d4", "f3d4", "b8c6"]),
    ("French, Winawer", ["e2e4", "e7e6", "d2d4", "d7d5", "b1c3", "f8b4", "e4e5", "c7c5"]),
    ("French, Classical", ["e2e4", "e7e6", "d2d4", "d7d5", "b1c3", "g8f6", "c1g5", "f8e7"]),
    ("French, Tarrasch", ["e2e4", "e7e6", "d2d4", "d7d5", "b1d2", "g8f6", "e4e5", "f6d7"]),
    ("Caro-Kann, Classical", ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3", "d5e4", "c3e4", "c8f5", "e4g3", "f5g6"]),
    ("Caro-Kann, Advance", ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5", "g1f3", "e7e6"]),
    ("Caro-Kann, Exchange", ["e2e4", "c7c6", "d2d4", "d7d5", "e4d5", "c6d5", "c2c4", "g8f6"]),
    ("Scandinavian", ["e2e4", "d7d5", "e4d5", "d8d5", "b1c3", "d5a5", "d2d4", "g8f6"]),
    ("Alekhine", ["e2e4", "g8f6", "e4e5", "f6d5", "d2d4", "d7d6", "g1f3", "d6e5", "f3e5"]),
    ("Pirc", ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "g1f3", "f8g7", "f1e2", "e8g8"]),
    ("Modern", ["e2e4", "g7g6", "d2d4", "f8g7", "b1c3", "d7d6", "f2f4", "c7c6"]),
    ("Kings Indian, Classical", ["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "f8g7", "e2e4", "d7d6", "g1f3", "e8g8", "f1e2", "e7e5"]),
    ("Kings Indian, Samisch", ["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "f8g7", "e2e4", "d7d6", "f2f3", "e8g8"]),
    ("Kings Indian, Four Pawns", ["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "f8g7", "e2e4", "d7d6", "f2f4"]),
    ("Grunfeld, Exchange", ["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "d7d5", "c4d5", "f6d5", "e2e4", "d5c3", "b2c3", "f8g7"]),
    ("Nimzo-Indian, Rubinstein", ["d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4", "e2e3", "e8g8"]),
    ("Nimzo-Indian, Classical", ["d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4", "d1c2", "e8g8"]),
    ("Queens Indian", ["d2d4", "g8f6", "c2c4", "e7e6", "g1f3", "b7b6", "g2g3", "c8b7", "f1g2", "f8e7"]),
    ("Benoni", ["d2d4", "g8f6", "c2c4", "c7c5", "d4d5", "e7e6", "b1c3", "e6d5", "c4d5", "d7d6"]),
    ("Benko Gambit", ["d2d4", "g8f6", "c2c4", "c7c5", "d4d5", "b7b5", "c4b5", "a7a6"]),
    ("Dutch, Leningrad", ["d2d4", "f7f5", "g2g3", "g8f6", "f1g2", "g7g6", "g1f3", "f8g7"]),
    ("Dutch, Classical", ["d2d4", "f7f5", "c2c4", "g8f6", "b1c3", "e7e6", "g1f3", "d7d5"]),
    ("Queens Gambit Declined", ["d2d4", "d7d5", "c2c4", "e7e6", "b1c3", "g8f6", "c1g5", "f8e7", "e2e3", "e8g8"]),
    ("Queens Gambit Accepted", ["d2d4", "d7d5", "c2c4", "d5c4", "g1f3", "g8f6", "e2e3", "e7e6", "f1c4", "c7c5"]),
    ("Slav", ["d2d4", "d7d5", "c2c4", "c7c6", "g1f3", "g8f6", "b1c3", "d5c4", "a2a4", "c8f5"]),
    ("Semi-Slav, Meran", ["d2d4", "d7d5", "c2c4", "c7c6", "g1f3", "g8f6", "b1c3", "e7e6", "e2e3", "b8d7", "f1d3", "d5c4", "d3c4", "b7b5"]),
    ("Catalan", ["d2d4", "g8f6", "c2c4", "e7e6", "g2g3", "d7d5", "f1g2", "f8e7", "g1f3", "e8g8"]),
    ("London", ["d2d4", "g8f6", "g1f3", "g7g6", "c1f4", "f8g7", "e2e3", "d7d6"]),
    ("English, Symmetrical", ["c2c4", "c7c5", "g1f3", "g8f6", "b1c3", "b8c6", "g2g3", "g7g6", "f1g2", "f8g7"]),
    ("English, Reversed Sicilian", ["c2c4", "e7e5", "b1c3", "g8f6", "g2g3", "d7d5", "c4d5", "f6d5", "f1g2", "d5b6"]),
    ("Reti", ["g1f3", "d7d5", "c2c4", "e7e6", "g2g3", "g8f6", "f1g2", "f8e7", "e1g1", "e8g8"]),
    ("Kings Indian Attack", ["g1f3", "d7d5", "g2g3", "g8f6", "f1g2", "c7c5", "e1g1", "b8c6", "d2d3", "e7e6"]),
    ("Trompowsky", ["d2d4", "g8f6", "c1g5", "e7e6", "e2e4", "h7h6", "g5f6", "d8f6"]),
    ("Chigorin", ["d2d4", "d7d5", "c2c4", "b8c6", "g1f3", "c8g4"]),
    ("Bird", ["f2f4", "d7d5", "g1f3", "g7g6", "e2e3", "f8g7"]),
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
    return elo, -400.0 * math.log10(1.0 / lo - 1.0), -400.0 * math.log10(1.0 / hi - 1.0)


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

    # Two games from the same position are not two independent samples: at a
    # fixed node budget they are the same game, so a repeat would silently
    # shrink the real sample size and make the confidence interval a lie.
    if args.rounds > len(OPENINGS):
        raise SystemExit(
          "--rounds is limited to %d here, one round per opening: repeating a "
          "position would replay the same game and invalidate the statistics"
          % len(OPENINGS))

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