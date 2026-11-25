#!/usr/bin/env python3
"""Pick the most spectacular Magic Chess win in a PGN and make it easy to watch.

Ranking is mechanical and printed with the game, so a reader can see why one
game was chosen over another instead of trusting the author. A game qualifies
only if Magic Chess won it; it then scores points for a mating finish, for
material it gave away and still won, for checks and king-zone pressure, and for
the size of the final material difference.

Output (in --out):

    best-game.pgn        one game, ready to paste into chess.com
    best-game.md         why this game, with the move list and key FENs
    key-positions.txt    FEN + explanation for the positions worth looking at
    ranking.txt          every win, with its score
"""

import argparse
import glob
import sys
from pathlib import Path

import chess
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parent))
from style_metrics import material  # single definition of piece values


def magic_colour(game, needles):
    """The colour whose name contains one of `needles`, or None."""
    for colour, key in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        name = game.headers.get(key, "").lower()
        if any(needle.lower() in name for needle in needles):
            return colour
    return None


def magic_won(game, needle):
    colour = magic_colour(game, needle)
    if colour is None:
        return False
    winner = {"1-0": chess.WHITE, "0-1": chess.BLACK}.get(game.headers.get("Result", "*"))
    return winner == colour


def review(game, needle):
    """Walk the game once and collect what makes it worth watching."""
    colour = magic_colour(game, needle)
    if colour is None:
        return None
    moves = list(game.mainline_moves())
    board = game.board()
    checks = 0
    zone_moves = 0
    sacrifices = []          # dicts: ply, san, swing, major, kept
    worst_deficit = 0
    peak_lead = 0
    for index, move in enumerate(moves):
        mover = board.turn
        before = material(board, colour) - material(board, not colour)
        san = board.san(move)
        piece = board.piece_at(move.from_square)
        piece_type = piece.piece_type if piece else chess.PAWN
        board.push(move)
        after = material(board, colour) - material(board, not colour)
        worst_deficit = min(worst_deficit, after)
        peak_lead = max(peak_lead, after)
        if mover != colour:
            continue
        if board.is_check():
            checks += 1
        zone = chess.BB_KING_ATTACKS[board.king(not colour)] | chess.BB_SQUARES[board.king(not colour)]
        if board.attacks(move.to_square) & zone:
            zone_moves += 1
        # The opponent replies with a capture: how much material does it cost,
        # and is the investment still missing six plies later? A sacrifice that
        # is immediately recovered is a trade, not a sacrifice.
        if index + 1 < len(moves) and not board.is_game_over():
            reply = moves[index + 1]
            if board.is_capture(reply):
                board.push(reply)
                swing = (material(board, colour) - material(board, not colour)) - after
                kept = False
                if swing <= -150 and index + 7 < len(moves):
                    for follow in moves[index + 2:index + 8]:
                        board.push(follow)
                    kept = (material(board, colour) - material(board, not colour)) <= after - 100
                    for _ in range(6):
                        board.pop()
                board.pop()
                if swing <= -150 and before > -150 and index + 1 <= 100:
                    sacrifices.append({
                        "ply": index + 1,
                        "san": san,
                        "swing": swing,
                        "major": piece_type in (chess.QUEEN, chess.ROOK),
                        "kept": kept,
                    })
    final_lead = material(board, colour) - material(board, not colour)
    mate = board.is_checkmate() and board.turn != colour
    major = sum(1 for s in sacrifices if s["major"] and s["kept"])
    minor = sum(1 for s in sacrifices if not s["major"] and s["kept"])
    score = 0.0
    score += 14.0 * major
    score += 6.0 * minor
    score += 0.8 * checks
    score += 0.25 * zone_moves
    if mate:
        score += 30.0
        for bound, bonus in ((120, 20.0), (90, 15.0), (70, 10.0)):
            if len(moves) <= bound:
                score += bonus
    score -= 0.2 * len(moves)
    score += max(0, peak_lead) / 200.0
    return {
        "colour": colour,
        "plies": len(moves),
        "checks": checks,
        "zone_moves": zone_moves,
        "sacrifices": sacrifices,
        "major": major,
        "minor": minor,
        "worst_deficit": worst_deficit,
        "peak_lead": peak_lead,
        "final_lead": final_lead,
        "mate": mate,
        "score": score,
    }


def key_positions(game, info, limit=4):
    """FENs worth pasting into chess.com: each sacrifice, plus the finish."""
    moves = list(game.mainline_moves())
    board = game.board()
    wanted = {item["ply"]: "sacrifice %s (%+d centipawns, held %s)"
              % (item["san"], item["swing"], "for good" if item["kept"] else "briefly")
              for item in info["sacrifices"] if item["major"] or item["kept"]}
    out = []
    for index, move in enumerate(moves):
        board.push(move)
        if index + 1 in wanted:
            out.append((index + 1, wanted[index + 1], board.fen()))
    out.append((len(moves), "final position", board.fen()))
    if len(out) > limit:
        out = out[:limit - 1] + out[-1:]
    return out


def move_text(game):
    board = game.board()
    words = []
    for move in game.mainline_moves():
        san = board.san(move)
        if board.turn == chess.WHITE:
            words.append("%d. %s" % (board.fullmove_number, san))
        else:
            words.append(san)
        board.push(move)
    return " ".join(words)


def main(argv=None):
    parser = argparse.ArgumentParser(description="pick the best Magic Chess win")
    parser.add_argument("pgn", nargs="+", help="PGN file(s) or globs")
    parser.add_argument("--magic", action="append", default=None,
                        help="substring of the Magic Chess name; repeatable (default: Magic)")
    parser.add_argument("--extra", type=int, default=2,
                        help="also export this many runners-up so the choice is not forced")
    parser.add_argument("--out", default="showcase")
    args = parser.parse_args(argv)
    args.magic = args.magic or ["Magic"]

    paths = []
    for pattern in args.pgn:
        hits = glob.glob(pattern)
        paths.extend(hits or [pattern])

    games = []
    total = 0
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as handle:
            while True:
                game = chess.pgn.read_game(handle)
                if game is None:
                    break
                total += 1
                if not magic_won(game, args.magic):
                    continue
                info = review(game, args.magic)
                if info:
                    games.append((info["score"], info, game, path))
    if not games:
        raise SystemExit("no Magic Chess win found in %s" % ", ".join(paths))
    games.sort(key=lambda row: -row[0])
    score, info, game, path = games[0]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    side = "White" if info["colour"] == chess.WHITE else "Black"
    pawns = 100.0
    why = [
        "%d plies, Magic Chess with %s" % (info["plies"], side),
        "checkmate" if info["mate"] else "won on the board",
        "%d checks, %d moves that land on the enemy king zone" % (info["checks"], info["zone_moves"]),
        "%d sacrificed piece(s) still missing six plies later (%d of them a queen or rook): %s"
        % (info["major"] + info["minor"],
           info["major"],
           ", ".join("%s at ply %d" % (item["san"], item["ply"])
                     for item in info["sacrifices"] if item["kept"]) or "none"),
        ("went %.1f pawns down at the worst point and still won" % (-info["worst_deficit"] / pawns))
        if info["worst_deficit"] < 0 else "never behind on material",
        "final material difference %+.1f pawns" % (info["final_lead"] / pawns),
    ]

    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
    pgn_text = game.accept(exporter).strip()
    (out / "best-game.pgn").write_text(pgn_text + "\n", encoding="utf-8")
    for rank in range(1, min(args.extra, len(games) - 1) + 1):
        _, meta, other, _ = games[rank]
        text = other.accept(exporter).strip()
        (out / ("runner-up-%d.pgn" % rank)).write_text(text + "\n", encoding="utf-8")
        print("runner-up %d: %d plies, %d checks, %d sacs, mate=%s (score %.1f)"
              % (rank, meta["plies"], meta["checks"], len(meta["sacrifices"]),
                 "yes" if meta["mate"] else "no", meta["score"]))

    ranking = []
    for rank, (value, meta, other, other_path) in enumerate(games, 1):
        name = other.headers.get("White" if meta["colour"] == chess.WHITE else "Black", "?")
        ranking.append("%2d. %6.1f  %s (%s), %d plies, %d checks, %d sacs, mate=%s  [%s]"
                       % (rank, value, name,
                          "White" if meta["colour"] == chess.WHITE else "Black",
                          meta["plies"], meta["checks"], len(meta["sacrifices"]),
                          "yes" if meta["mate"] else "no", Path(other_path).name))
    (out / "ranking.txt").write_text(
        "Magic Chess wins: %d of %d game(s), ranked by spectacle score\n\n" % (len(games), total)
        + "\n".join(ranking) + "\n", encoding="utf-8")

    positions = [(0, "start of the game", game.board().fen())] + key_positions(game, info)
    (out / "key-positions.txt").write_text(
        "\n\n".join("ply %d (%s)\n%s" % (ply, label, fen) for ply, label, fen in positions) + "\n",
        encoding="utf-8")

    md = [
        "# The best Magic Chess win in this match",
        "",
        "%s vs %s, %s." % (game.headers.get("White", "?"), game.headers.get("Black", "?"),
                           game.headers.get("Result", "?")),
        "",
        "Ranked first of %d Magic Chess wins among %d games, by a mechanical score" % (len(games), total),
        "(%.1f points; the rest are listed in `ranking.txt`):" % score,
        "",
    ] + ["* " + line for line in why] + [
        "",
        "## Final position",
        "",
        "    " + positions[-1][2],
        "",
        "Start position, if chess.com asks where the game begins:",
        "",
        "    " + positions[0][2],
        "",
        "## The game",
        "",
        move_text(game),
        "",
        "## Paste this into chess.com",
        "",
        "1. Open <https://www.chess.com/analysis> and choose *Load PGN* (also under",
        "   Play -> Import); the block below is the whole game.",
        "2. To jump straight to one moment, open the board-setup panel and paste the",
        "   matching FEN from `key-positions.txt`.",
        "",
        "```",
        pgn_text,
        "```",
        "",
    ]
    (out / "best-game.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(why))
    print("wrote %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())