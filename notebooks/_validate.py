import json, sys
from pathlib import Path
nb = json.loads(Path("notebooks/kaggle-benchmark.ipynb").read_text(encoding="utf-8"))
assert nb["nbformat"] == 4
codes = [c for c in nb["cells"] if c["cell_type"] == "code"]
print("cells", len(nb["cells"]), "code", len(codes))
for i, cell in enumerate(codes):
    src = "".join(cell["source"])
    compile(src.replace("!pip", "pass # !pip"), f"cell{i}", "exec")
print("all code cells compile")
for c in nb["cells"]:
    if c["cell_type"] == "markdown":
        assert c["source"] and c["source"][0].strip(), c
print("markdown cells non-empty")