import json, sys, collections
from pathlib import Path
sys.path.insert(0, "notebooks")
import mcbench

pgn = Path(r"D:\tune3\tuning\match-guard200-attack150.pgn")
import chess.pgn
with open(pgn) as f:
    g = chess.pgn.read_game(f)
print("headers:", dict(g.headers))

names = [g.headers["White"], g.headers["Black"]]
res = mcbench.analyse(pgn, names)
print(json.dumps({k: v for k, v in res.items() if k not in ("per_colour",)}, indent=1)[:1200])
print("pairing:", res["pairing_ok"], res["pairing_notes"][:2])

facts = {"magic_release_sha256": "cba89f30", "magic_commit": "3d202e2abcdef", "sf_commit": mcbench.SF_COMMIT,
         "net_sha256": mcbench.NET_SHA, "cutechess": "cutechess-cli 1.3.1", "compiler": "g++ 11",
         "arch": "avx2", "platform": "Linux-6.2-x86_64", "cpus": 4, "ram_gib": 30, "pairs": 300,
         "book_source": mcbench.BOOK_URL, "bench": {"stockfish19": 2497913, "magic_tal0": 2497913,
         "magic_default": 2528874}, "nodes": 15000, "threads": 1, "hash_mb": 64}
rep = mcbench.render_report(facts, [res])
print(rep[:2500])