#!/usr/bin/env python3
"""Measure the playing style that shows up in a PGN file.

The point of Magic Chess is not a label on a UCI option: it is a measurably
more attacking, more sacrificial game. This script reads the PGN written by
scripts/match.py and, for every move in every game, records

  * how often the side to move gave check,
  * how often it moved a piece to a square that attacks the enemy king zone,
  * how often it kept playing while a pawn or more down in material,
  * how many of those material-deficit games it went on to win,
  * and how often it offered material: a move that leaves the mover at least a
    pawn down after the opponent's immediate capture, from a position that was
    not already lost on material. That last one is the closest cheap analogue
    of the "sacrifice rate" in Stefan Pohl's Engine Aggressiveness Statistics.

Both engines are measured with exactly the same code, so the numbers can be
compared directly.
"""

import argparse
import json
import sys

import chess
import chess.pgn

VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}


def material(board, colour):
    return sum(value * len(board.pieces(piece, colour)) for piece, value in VALUES.items())


def king_zone(board, colour):
    king = board.king(colour)
    if king is None:
        return 0
    return chess.BB_KING_ATTACKS[king] | chess.BB_SQUARES[king]


def new_stats():
    return {
        "moves": 0,
        "checks": 0,
        "zone_moves": 0,
        "pawn_storms": 0,
        "deficit_moves": 0,
        "deficit_games": 0,
        "deficit_wins": 0,
        "sacrifices": 0,
        "sacrifice_games": 0,
        "games": 0,
        "wins": 0,
        "draws": 0,
        "losses": 0,
        "plies": 0,
    }


def analyse(game, by_name):
    board = game.board()
    names = {chess.WHITE: game.headers.get("White", "?"),
             chess.BLACK: game.headers.get("Black", "?")}
    result = game.headers.get("Result", "*")
    moves = list(game.mainline_moves())

    deficit_seen = {chess.WHITE: False, chess.BLACK: False}
    sacrificed = {chess.WHITE: False, chess.BLACK: False}

    for index, move in enumerate(moves):
        mover = board.turn
        name = names[mover]
        stats = by_name.setdefault(name, new_stats())

        balance = material(board, mover) - material(board, not mover)
        if balance <= -100:
            stats["deficit_moves"] += 1
            deficit_seen[mover] = True

        piece = board.piece_at(move.from_square)
        is_pawn_push = piece is not None and piece.piece_type == chess.PAWN

        board.push(move)
        stats["moves"] += 1

        if board.is_check():
            stats["checks"] += 1

        attackers = board.attacks(move.to_square) & king_zone(board, not mover)
        if attackers:
            stats["zone_moves"] += 1
            if is_pawn_push:
                stats["pawn_storms"] += 1

        # A sacrifice, for this measurement: the move hands the opponent a
        # capture that leaves the mover at least a pawn down, from a position
        # that was not already lost. Exchanges net out to roughly zero and are
        # therefore not counted.
        if index + 1 < len(moves) and balance > -100 and not board.is_game_over():
            reply = moves[index + 1]
            if board.is_capture(reply):
                board.push(reply)
                after = material(board, mover) - material(board, not mover)
                board.pop()
                if after - balance <= -100:
                    stats["sacrifices"] += 1
                    sacrificed[mover] = True

    for colour, name in names.items():
        stats = by_name.setdefault(name, new_stats())
        stats["games"] += 1
        stats["plies"] += len(board.move_stack)
        if deficit_seen[colour]:
            stats["deficit_games"] += 1
        if sacrificed[colour]:
            stats["sacrifice_games"] += 1
        if result == "1-0":
            stats["wins" if colour == chess.WHITE else "losses"] += 1
        elif result == "0-1":
            stats["wins" if colour == chess.BLACK else "losses"] += 1
        else:
            stats["draws"] += 1
        if deficit_seen[colour] and result != "1/2-1/2" and result != "*":
            winner = chess.WHITE if result == "1-0" else chess.BLACK
            if winner == colour:
                stats["deficit_wins"] += 1


def rates(stats):
    moves = max(stats["moves"], 1)
    games = max(stats["games"], 1)
    return {
        "games": stats["games"],
        "moves": stats["moves"],
        "avg_plies": stats["plies"] / games,
        "checks_per_100_moves": 100.0 * stats["checks"] / moves,
        "king_zone_moves_per_100": 100.0 * stats["zone_moves"] / moves,
        "pawn_storm_per_100": 100.0 * stats["pawn_storms"] / moves,
        "deficit_moves_per_100": 100.0 * stats["deficit_moves"] / moves,
        "sacrifices_per_100_moves": 100.0 * stats["sacrifices"] / moves,
        "sacrifice_games_pct": 100.0 * stats["sacrifice_games"] / games,
        "deficit_games_pct": 100.0 * stats["deficit_games"] / games,
        "deficit_wins": stats["deficit_wins"],
        "win_pct": 100.0 * stats["wins"] / games,
        "draw_pct": 100.0 * stats["draws"] / games,
        "loss_pct": 100.0 * stats["losses"] / games,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pgn")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    by_name = {}
    games = 0
    with open(args.pgn, "r", encoding="utf-8") as handle:
        while True:
            game = chess.pgn.read_game(handle)
            if game is None:
                break
            if not game.headers.get("Result"):
                continue
            analyse(game, by_name)
            games += 1

    table = {name: rates(stats) for name, stats in by_name.items()}
    print("games: %d" % games)
    header = ("%-24s %5s %6s %6s %7s %8s %7s %6s" %
              ("engine", "games", "check%", "zone%", "storm%", "deficit%", "defGms%", "win%"))
    print(header)
    print("-" * len(header))
    for name, row in sorted(table.items()):
        print("%-24s %5d %6.1f %6.1f %7.1f %8.1f %7.1f %6.1f"
              % (name, row["games"], row["checks_per_100_moves"],
                 row["king_zone_moves_per_100"], row["pawn_storm_per_100"],
                 row["deficit_moves_per_100"], row["deficit_games_pct"], row["win_pct"]))

    summary = {"games": games, "engines": table}
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(summary, handle, indent=2)
    print("")
    print(json.dumps(summary["engines"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())