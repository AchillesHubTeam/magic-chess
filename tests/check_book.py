#!/usr/bin/env python3
"""Verify the project opening book.

`book/talon.pgn` is played through cutechess's PGN book reader, which replays
the moves on the board and then lets the engines take over. A typo in a line
would therefore either abort a match or, worse, silently start games from a
position the line never reaches. This checks every line with python-chess:
legal, not already over, long enough to have character, and no duplicates.
"""

import sys
from pathlib import Path

import chess
import chess.pgn

MIN_PLIES = 6
MIN_LINES = 12


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path = Path(argv[0] if argv else "book/talon.pgn")
    problems = []
    seen = {}
    lines = 0
    with open(path, encoding="utf-8") as handle:
        while True:
            game = chess.pgn.read_game(handle)
            if game is None:
                break
            lines += 1
            moves = list(game.mainline_moves())
            board = game.board()
            san = []
            try:
                for move in moves:
                    san.append(board.san(move))
                    board.push(move)
            except Exception as error:
                problems.append("line %d: illegal move (%s)" % (lines, error))
                continue
            key = " ".join(san)
            if key in seen:
                problems.append("line %d duplicates line %d" % (lines, seen[key]))
            seen[key] = lines
            if len(moves) < MIN_PLIES:
                problems.append("line %d has only %d plies" % (lines, len(moves)))
            if board.is_game_over():
                problems.append("line %d is already finished" % lines)
            if board.status() != chess.STATUS_VALID:
                problems.append("line %d ends in an illegal position" % lines)
    if lines < MIN_LINES:
        problems.append("only %d lines; expected at least %d" % (lines, MIN_LINES))
    for problem in problems:
        print("FAIL %s" % problem)
    if problems:
        return 1
    print("OK: %d legal, distinct opening lines in %s" % (lines, path))
    return 0


if __name__ == "__main__":
    sys.exit(main())