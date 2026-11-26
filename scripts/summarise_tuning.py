#!/usr/bin/env python3
"""Summarises the tuning experiment: strength and style per configuration.

Reads the match-*.json and style-*.json files produced by the Tuning workflow
and prints one markdown table row per configuration.
"""

import argparse
import json
import os


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("matches", nargs="+", help="match-*.json and style-*.json files")
    args = ap.parse_args()

    matches, styles = {}, {}
    for path in args.matches:
        name = os.path.basename(path)
        if name.startswith("match-") and name.endswith(".json"):
            matches[name[len("match-"):-len(".json")]] = load(path)
        elif name.startswith("style-") and name.endswith(".json"):
            styles[name[len("style-"):-len(".json")]] = load(path)

    order = sorted(matches)
    print("## Style configurations against Stockfish 19")
    print()
    print("Each row is 104 games (52 openings, both colours) at 8000 nodes per")
    print("move, one thread, 64 MiB hash. A negative Elo means the configuration")
    print("scored worse than the reference Stockfish 19.")
    print()
    print("| configuration | W/D/L | score | Elo [95% CI] | checks/100 | king zone/100 |"
          " pawn storms/100 | pawn down/100 | sacrifices/100 |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for name in order:
        m = matches[name]
        elo = "%+.1f [%+.1f, %+.1f]" % (m["elo"], m["elo_low"], m["elo_high"])
        s = styles.get(name, {}).get("engines", {}).get(name, {})
        print("| %s | %d/%d/%d | %.1f%% | %s | %.2f | %.2f | %.2f | %.2f | %.2f |"
              % (name, m["wins"], m["draws"], m["losses"], 100 * m["score"], elo,
                 s.get("checks_per_100_moves", 0), s.get("king_zone_moves_per_100", 0),
                 s.get("pawn_storm_per_100", 0), s.get("deficit_moves_per_100", 0),
                 s.get("sacrifices_per_100_moves", 0)))
    print()
    print("Reference Stockfish 19 in the same games:")
    print()
    for name in order:
        s = styles.get(name, {}).get("engines", {}).get("Stockfish 19", {})
        if s:
            print("* checks %.2f, king zone %.2f, storms %.2f, a pawn down %.2f, "
                  "sacrifices %.2f per 100 moves"
                  % (s.get("checks_per_100_moves", 0), s.get("king_zone_moves_per_100", 0),
                     s.get("pawn_storm_per_100", 0), s.get("deficit_moves_per_100", 0),
                     s.get("sacrifices_per_100_moves", 0)))
            break


if __name__ == "__main__":
    main()
