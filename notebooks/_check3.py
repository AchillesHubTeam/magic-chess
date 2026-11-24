import sys
sys.path.insert(0, r"D:\MagicChess\notebooks")
import mcbench as m
print(m.elo_from_score(0.51, 104))
print(m.elo_from_score(1.0, 4), m.elo_from_score(0.0, 4), m.elo_from_score(0.625, 4))