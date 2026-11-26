"""Adoption match, run as a Kaggle CPU kernel.

Plays the candidate network against the shipped one at a fixed node budget on
the same engine binary, and only recommends adoption when the candidate scores
above the threshold. The gate exists so that a fine-tune can never ship on the
strength of its training loss.
"""

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile

CONFIG = __CONFIG__


def find_tree(root="/kaggle/input", depth=6, name="Makefile"):
    """Locate the source tree under the read-only input mount."""
    if not os.path.isdir(root):
        return None
    for entry in sorted(os.listdir(root)):
        path = os.path.join(root, entry)
        print("input:", path, flush=True)
        if os.path.isdir(path):
            for sub in sorted(os.listdir(path))[:6]:
                print("  -", sub, flush=True)
    if root == "/kaggle/input":
        for sub in ("datasets", "kernels"):
            path = os.path.join(root, sub)
            if os.path.isdir(path):
                print("input:", path, sorted(os.listdir(path))[:4], flush=True)
    stack = [(root, 0)]
    while stack:
        current, level = stack.pop(0)
        if os.path.exists(os.path.join(current, "src", name)):
            return current
        if level < depth:
            for entry in sorted(os.listdir(current)):
                path = os.path.join(current, entry)
                if os.path.isdir(path):
                    stack.append((path, level + 1))
    return None


def prepare_source(spec):
    """Return a writable copy of the source tree.

    Kaggle mounts datasets read-only, and whether the uploaded archive is
    unpacked or kept whole depends on how it was uploaded, so the tree is
    located by looking for the build files rather than by trusting a path.
    """
    work = "/tmp/mc"
    dest = os.path.join(work, "magic-chess")
    if os.path.isdir(dest):
        return dest
    os.makedirs(work, exist_ok=True)
    source = spec if os.path.isdir(spec) else find_tree()
    if source:
        shutil.copytree(source, dest)
    else:
        with tarfile.open(spec) as archive:
            archive.extractall(work)
        if not os.path.isdir(dest):
            found = find_tree(work, depth=2)
            dest = found or dest
    return dest


def run(cmd, cwd=None, check=True):
    print("$", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=cwd, text=True)
    if check and result.returncode != 0:
        raise SystemExit("command failed: %s" % " ".join(cmd))
    return result.returncode


def main():
    work = "/tmp/mc"
    repo = prepare_source(CONFIG["source"])
    run([sys.executable, "scripts/fetch_nnue.py"], cwd=repo)
    run(["make", "-j4", "build", "ARCH=x86-64-avx2", "COMP=gcc"], cwd=os.path.join(repo, "src"))
    run([sys.executable, "-m", "pip", "install", "--quiet", "python-chess"])
    # The training kernel also keeps earlier networks, so which one to compare
    # is a configuration choice instead of a hard-coded name.
    name = CONFIG.get("candidate_name", "candidate.nnue")
    found = sorted(glob.glob(os.path.join("/kaggle/input", "**", name),
                             recursive=True))
    if not found:
        raise SystemExit("no candidate network under /kaggle/input")
    candidate = found[0]
    print("candidate:", candidate, os.path.getsize(candidate), flush=True)
    run([sys.executable, "scripts/nnue_gate.py",
         "--engine", "src/magic-chess",
         "--candidate", candidate,
         "--reference", "src/nn-1a298aa575a0.nnue",
         "--games", str(CONFIG["games"]),
         "--nodes", str(CONFIG["nodes"]),
         "--workers", "4",
         "--threshold", str(CONFIG["threshold"]),
         "--out", os.path.join(repo, "gate.json")], cwd=repo, check=False)
    gate = os.path.join(repo, "gate.json")
    if os.path.exists(gate):
        with open(gate) as handle:
            summary = json.load(handle)
        # Record which bytes were compared: a network that failed to load
        # would leave the two sides identical, and the hashes make that
        # visible instead of hiding it behind a 50% score.
        summary["candidate_sha256"] = hashlib.sha256(
            open(candidate, "rb").read()).hexdigest()
        summary["reference_sha256"] = hashlib.sha256(
            open(os.path.join(repo, "src", "nn-1a298aa575a0.nnue"), "rb").read()
        ).hexdigest()
        print(json.dumps(summary, indent=2), flush=True)
        with open("/kaggle/working/gate.json", "w") as out:
            json.dump(summary, out, indent=2)
    else:
        raise SystemExit("the match produced no result")


if __name__ == "__main__":
    main()