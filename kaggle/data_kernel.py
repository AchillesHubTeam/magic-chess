"""Self-play data generation, run as a Kaggle CPU kernel.

Builds the engine from the source snapshot, plays the engine against itself at a
fixed node budget, and writes a binpack file to /kaggle/working so a later
kernel can train on it. Data generation is the slow part and needs cores, not a
GPU, so it gets the four-core CPU runtime and its own twelve-hour session.
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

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


def run(cmd, cwd=None, env=None, check=True):
    print("$", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=cwd, env=env, text=True)
    if check and result.returncode != 0:
        raise SystemExit("command failed: %s" % " ".join(cmd))
    return result.returncode


def main():
    started = time.time()
    work = "/tmp/mc"
    repo = prepare_source(CONFIG["source"])
    print("repo:", os.listdir(repo)[:12], flush=True)

    run([sys.executable, "scripts/fetch_nnue.py"], cwd=repo)
    run(["make", "-j4", "build", "ARCH=x86-64-avx2", "COMP=gcc"], cwd=os.path.join(repo, "src"))

    # The binpack format lives in the trainer; using its header beats
    # reimplementing a binary format that can change upstream.
    run(["bash", "-c", "apt-get install -y -qq libzstd-dev >/dev/null 2>&1 || true"])
    run(["git", "clone", "--quiet",
         "https://github.com/official-stockfish/nnue-pytorch.git", "trainer"], cwd=work)
    run(["git", "checkout", "--quiet", CONFIG["sha"]], cwd=os.path.join(work, "trainer"))
    headers = sorted(glob.glob(os.path.join(work, "trainer", "**", "binpack.h"),
                                recursive=True))
    if not headers:
        raise SystemExit("binpack.h not found in the trainer checkout")
    print("binpack header:", headers[0], flush=True)
    run(["g++", "-O2", "-std=c++20", "-I", os.path.dirname(headers[0]),
         "tools/binpack_writer.cpp", "-o", "binpack_writer", "-lzstd"], cwd=repo)

    run([sys.executable, "-m", "pip", "install", "--quiet", "python-chess"])
    minutes = CONFIG["minutes"] - (time.time() - started) / 60.0
    minutes = max(15.0, minutes)
    # One self-play process per core. A single process leaves three of the four
    # cores of the session idle, which is why the previous run needed eleven
    # hours to produce what four processes can produce in three.
    workers = max(1, int(CONFIG.get("workers", 4)))
    outputs, procs = [], []
    for worker in range(workers):
        out = "/kaggle/working/data-%02d.binpack" % worker
        outputs.append(out)
        pipeline = " ".join([
            sys.executable, "scripts/gen_training_data.py",
            "--engine", "src/magic-chess",
            "--minutes", "%.1f" % minutes,
            "--nodes", str(CONFIG["nodes"]),
            "--seed", str(CONFIG["seed"] + worker),
            "|", "./binpack_writer", out])
        print("$", pipeline, flush=True)
        procs.append(subprocess.Popen(pipeline, cwd=repo, shell=True))
    codes = [proc.wait() for proc in procs]
    print("workers exits:", codes, flush=True)
    for out, code in zip(outputs, codes):
        if code != 0 or not os.path.exists(out) or os.path.getsize(out) == 0:
            raise SystemExit("self-play worker produced no data: %s (%s)" % (out, code))
    total = sum(os.path.getsize(path) for path in outputs)
    size = total / (1 << 20)
    print("binpack: %.1f MiB in %.1f min" % (size, (time.time() - started) / 60.0), flush=True)
    with open("/kaggle/working/summary.json", "w") as handle:
        json.dump({"bytes": total, "nodes": CONFIG["nodes"], "files": len(outputs),
                   "minutes": round((time.time() - started) / 60.0, 1)}, handle)


if __name__ == "__main__":
    main()