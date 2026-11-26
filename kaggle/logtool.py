import json
import sys

path = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else path + ".txt"
raw = open(path, encoding="utf-8").read().strip()
entries = []
try:
    entries = json.loads(raw)
except json.JSONDecodeError:
    for line in raw.splitlines():
        line = line.strip().rstrip(",")
        if line.startswith("{"):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
text = "".join(entry.get("data", "") for entry in entries)
open(out, "w", encoding="utf-8").write(text)
print(out, len(text), "chars", len(entries), "entries")