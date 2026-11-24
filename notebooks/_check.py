import json
from pathlib import Path
nb = json.loads(Path("notebooks/kaggle-benchmark.ipynb").read_text(encoding="utf-8"))
codes = [c for c in nb["cells"] if c["cell_type"] == "code"]
print("cells", len(nb["cells"]), "code", len(codes))
for i, cell in enumerate(codes):
    compile("".join(cell["source"]), "cell%d" % i, "exec")
print("all code cells compile")
print("---".join([""]), codes[1]["source"][0].strip())