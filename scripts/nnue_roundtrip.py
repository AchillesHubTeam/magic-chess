#!/usr/bin/env python3
"""Prove that the trainer can read and write the shipped network unchanged.

A fine-tune is only meaningful if the trainer understands the architecture of
nn-1a298aa575a0.nnue: same feature blocks, same layer sizes, same quantization.
Deserializing the network and serializing it again checks exactly that, and it
checks it in minutes instead of after a night of training. If the round trip
reproduces the file byte for byte, the architecture configuration is right.
"""

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

FEATURES = [
    "Full_Threats+PP_3Wide+HalfKAv2_hm^",
    "HalfKAv2_hm^+PP_3Wide+Full_Threats",
    "Full_Threats+HalfKAv2_hm^+PP_3Wide",
]


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def header(path):
    with open(path, "rb") as handle:
        raw = handle.read(12)
    if len(raw) < 12:
        return None
    version, hash_value, size = struct.unpack("<III", raw)
    return {"version": version, "hash": hash_value, "description_size": size,
            "size": os.path.getsize(path)}


def run(cmd, cwd=None):
    print("$", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout[-3000:])
        print(result.stderr[-3000:], file=sys.stderr)
    return result.returncode, result.stdout, result.stderr


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--trainer", required=True, help="nnue-pytorch checkout")
    parser.add_argument("--net", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--out", default="roundtrip.json")
    args = parser.parse_args(argv)

    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    original = header(args.net)
    original_sha = digest(args.net)
    print("original:", json.dumps(original), original_sha[:16], flush=True)

    summary = {"original": original, "original_sha256": original_sha,
               "features": None, "roundtrip_sha256": None, "identical": False}

    for features in FEATURES:
        model = work / "model.pt"
        back = work / "roundtrip.nnue"
        for path in (model, back):
            if path.exists():
                path.unlink()
        code, _, err = run([sys.executable, "serialize.py", str(Path(args.net).resolve()),
                            str(model), "--features", features], cwd=args.trainer)
        if code != 0 or not model.exists():
            print("deserialize failed for %s" % features, flush=True)
            continue
        code, _, err = run([sys.executable, "serialize.py", str(model), str(back)],
                           cwd=args.trainer)
        if code != 0 or not back.exists():
            print("serialize failed for %s" % features, flush=True)
            continue
        produced = header(back)
        sha = digest(back)
        same_header = (produced is not None and produced["version"] == original["version"]
                       and produced["size"] == original["size"])
        print("features %s -> version %s size %s sha %s"
              % (features, hex(produced["version"]) if produced else None,
                 produced["size"] if produced else None, sha[:16]), flush=True)
        if same_header:
            summary["features"] = features
            summary["roundtrip_sha256"] = sha
            summary["identical"] = sha == original_sha
            break

    if summary["features"] is None:
        print("SMOKE_FAIL no feature set reproduced the network", file=sys.stderr)
        Path(args.out).write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return 1

    # The engine must be able to load the reproduced file: same bench node count,
    # which only happens when the evaluation it computes is identical.
    back = work / "roundtrip.nnue"
    counts = {}
    for label, net in (("embedded", None), ("roundtrip", str(back))):
        cmd = [args.engine]
        if net:
            cmd += ["setoption", "name", "EvalFile", "value", net]
        cmd += ["bench", "16", "1", "11"]
        code, out, err = run(cmd)
        text = out + err
        nodes = None
        for line in text.splitlines():
            if "Nodes searched" in line:
                try:
                    nodes = int(line.split(":")[1].strip())
                except Exception:
                    pass
        counts[label] = nodes
        print("%s bench nodes: %s" % (label, nodes), flush=True)
    summary["bench"] = counts
    summary["loads_and_evaluates_identically"] = (counts["embedded"] is not None
                                                  and counts["embedded"] == counts["roundtrip"])
    Path(args.out).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("SMOKE_FEATURES=%s" % summary["features"])
    print("SMOKE_IDENTICAL=%s" % str(summary["identical"]).lower())
    print("SMOKE_BENCH_EQUAL=%s" % str(summary["loads_and_evaluates_identically"]).lower())
    return 0


if __name__ == "__main__":
    sys.exit(main())