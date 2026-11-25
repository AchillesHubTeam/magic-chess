#!/usr/bin/env python3
"""Prove that the trainer can read and write the shipped network unchanged.

A fine-tune is only meaningful if the trainer understands the architecture of
nn-1a298aa575a0.nnue: same feature blocks, same layer sizes, same quantization.
Deserializing the network and serializing it again checks exactly that, and it
checks it in minutes instead of after a night of training.

The network stores a hash of the arithmetic that produced it, so the trainer
either agrees with the file or says so in one line. Several trainer revisions
are tried because the architecture moved over time and the file is older than
the current trainer; the first revision that accepts the file is the one to
train with.
"""

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

CANDIDATES = [
    ("ac06a7dd510ef595e057b9eb8a2949496692dd02", "Full_Threats+PP_3Wide+HalfKAv2_hm^"),
    ("b5f65bfb38ea3e1c14ccf1c0f286db0ad2c96c24", "Full_Threats+PP_3Wide+HalfKAv2_hm^"),
    ("ed84cc1fd2255faa0f33dcfa7839c9b6b4bb49b8", "Full_Threats+PP_3Wide+HalfKAv2_hm^"),
    ("24a311371095bb5145a88fdab0c65163bd3480b3", "Full_Threats+PP_3Wide+HalfKAv2_hm^"),
    ("c625702757b58999611b006b5a03e3e1c5e142ea", "Full_Threats+PP_3Wide+HalfKAv2_hm^"),
    ("aa7f4818b42fdc0230f0f85e54046fb34085f348", "Full_Threats+PP_3Wide+K32H3^"),
    ("aa7f4818b42fdc0230f0f85e54046fb34085f348", "Full_Threats+PP_3Wide+K32H3"),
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
    return result.returncode, result.stdout, result.stderr


def checkout(trainer, sha):
    code, _, err = run(["git", "checkout", "--quiet", sha], cwd=trainer)
    if code != 0:
        run(["git", "fetch", "--quiet", "origin", sha], cwd=trainer)
        code, _, err = run(["git", "checkout", "--quiet", sha], cwd=trainer)
    return code == 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--trainer", required=True, help="nnue-pytorch checkout")
    parser.add_argument("--net", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--out", default="roundtrip.json")
    args = parser.parse_args(argv)

    net = str(Path(args.net).resolve())
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    original = header(net)
    original_sha = digest(net)
    print("original:", json.dumps(original), original_sha[:16], flush=True)

    summary = {"original": original, "original_sha256": original_sha,
               "sha": None, "features": None, "roundtrip_sha256": None,
               "identical": False, "attempts": []}
    model = work / "model.pt"
    back = work / "roundtrip.nnue"

    for sha, features in CANDIDATES:
        attempt = {"sha": sha, "features": features, "error": None}
        summary["attempts"].append(attempt)
        if not checkout(args.trainer, sha):
            attempt["error"] = "checkout failed"
            continue
        for path in (model, back):
            if path.exists():
                path.unlink()
        code, out, err = run([sys.executable, "serialize.py", net, str(model),
                              "--features", features], cwd=args.trainer)
        if code != 0 or not model.exists():
            tail = [l for l in (out + err).splitlines() if l.strip()][-1:]
            attempt["error"] = tail[0][:300] if tail else "serialize failed"
            print("rejected %s: %s" % (sha[:10], attempt["error"]), flush=True)
            continue
        code, out, err = run([sys.executable, "serialize.py", str(model), str(back)],
                             cwd=args.trainer)
        if code != 0 or not back.exists():
            tail = [l for l in (out + err).splitlines() if l.strip()][-1:]
            attempt["error"] = tail[0][:300] if tail else "write failed"
            print("write failed %s: %s" % (sha[:10], attempt["error"]), flush=True)
            continue
        produced = header(str(back))
        attempt["version"] = produced["version"]
        attempt["size"] = produced["size"]
        same_header = (produced is not None and produced["version"] == original["version"]
                       and produced["size"] == original["size"])
        if not same_header:
            attempt["error"] = "header differs after round trip"
            continue
        attempt["roundtrip_sha256"] = digest(str(back))
        attempt["identical"] = attempt["roundtrip_sha256"] == original_sha
        summary["sha"] = sha
        summary["features"] = features
        summary["roundtrip_sha256"] = attempt["roundtrip_sha256"]
        summary["identical"] = attempt["identical"]
        print("accepted %s (%s), identical=%s" % (sha[:10], features,
                                                  attempt["identical"]), flush=True)
        break

    if summary["sha"] is None:
        print("SMOKE_FAIL no trainer revision accepted the network", file=sys.stderr)
        Path(args.out).write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return 1

    # The engine must be able to load the reproduced file: equal bench node
    # counts only happen when the evaluation it computes is identical.
    counts = {}
    for label, candidate in (("embedded", None), ("roundtrip", str(back))):
        cmd = [args.engine]
        if candidate:
            cmd += ["setoption", "name", "EvalFile", "value", candidate]
        cmd += ["bench", "16", "1", "11"]
        code, out, err = run(cmd)
        nodes = None
        for line in (out + err).splitlines():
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
    print("SMOKE_SHA=%s" % summary["sha"])
    print("SMOKE_FEATURES=%s" % summary["features"])
    print("SMOKE_IDENTICAL=%s" % str(summary["identical"]).lower())
    print("SMOKE_BENCH_EQUAL=%s" % str(summary["loads_and_evaluates_identically"]).lower())
    return 0


if __name__ == "__main__":
    sys.exit(main())