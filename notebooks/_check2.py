import sys, json
sys.path.insert(0, r"D:\MagicChess\notebooks")
import mcbench as m
p = r"D:\tune3\tuning\match-guard200-attack150.pgn"
r = m.analyse(p, ["MagicChess", "Stockfish19"])
st = r["per_engine"]["MagicChess"]
print("games", r["games"], "score %.4f" % st["score"], "elo %.1f" % st["elo"], st["elo_low"], st["elo_high"])
print("pairing", r["pairing_ok"], r["terminations"])
facts = {"pairs": 52, "nodes": 15000, "platform": "Linux", "cpus": 2, "ram_gib": 7, "bench": {"stockfish19": 2497913, "magic_tal0": 2497913}}
res = {"label": "match", "pgn": p, "command": "cutechess-cli ..."}
res.update(r)
txt = m.render_report(facts, [res])
print(txt[:900])
print("---")
print([l for l in txt.splitlines() if "Elo" in l][:2])
print("edge:", m.elo_from_score(1.0, 4), m.elo_from_score(0.0, 4))