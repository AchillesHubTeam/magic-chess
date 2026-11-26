#!/usr/bin/env python3
"""Drive the fine-tune pipeline on Kaggle from this machine.

GitHub Actions hosts the repository and the tests, but training wants a GPU and
self-play wants four cores without a six-hour ceiling, and Kaggle gives both for
free. This script packages the source as a private dataset, generates the three
kernel scripts, pushes them, waits for each session, and downloads the results.

Nothing here runs a chess engine: the compute happens in the kernels.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
KAGGLE = REPO / "kaggle"
CONFIG_DIR = REPO / ".kaggle"

DEFAULTS = {
    "dataset": "magic-chess-src",
    "data_kernel": "mc-data",
    "train_kernel": "mc-train",
    "gate_kernel": "mc-gate",
    "build_kernel": "mc-build",
    "base": "d60859c3ea823cbe4b39add66c6ddbe43e957316",
    "sha": "ac06a7dd510ef595e057b9eb8a2949496692dd02",
    "features": "Full_Threats+PP_3Wide+HalfKAv2_hm^",
    "data_minutes": 660,
    "nodes": 900,
    "train_minutes": 240,
    "batch_size": 16384,
    "epoch_size": 5000000,
    "max_epochs": 100,
    "lr": 0.0001,
    "games": 400,
    "gate_nodes": 15000,
    "threshold": 0.525,
    "candidate_name": "candidate.nnue",
}


def token():
    path = CONFIG_DIR / "access_token"
    value = os.environ.get("KAGGLE_API_TOKEN", "").strip()
    if not value and path.exists():
        value = path.read_text().strip()
    if not value:
        raise SystemExit("missing Kaggle token: put it in %s" % path)
    return value


def kaggle(*args, check=True):
    env = os.environ.copy()
    env["KAGGLE_CONFIG_DIR"] = str(CONFIG_DIR)
    env["KAGGLE_API_TOKEN"] = token()
    print("$ kaggle", " ".join(args), flush=True)
    result = subprocess.run(["kaggle", *args], env=env, capture_output=True, text=True)
    text = (result.stdout or "") + (result.stderr or "")
    if text.strip():
        print(text.strip()[-2000:], flush=True)
    if check and result.returncode != 0:
        raise SystemExit("kaggle %s failed" % " ".join(args))
    return text


def account():
    path = CONFIG_DIR / "username"
    if path.exists():
        return path.read_text().strip()
    text = kaggle("datasets", "list", "--mine", "-p", "1", check=False)
    for line in text.splitlines():
        if "/" in line and "ref" not in line:
            return line.split("/")[0].strip()
    raise SystemExit("could not determine the Kaggle account name")


def package(settings):
    out = KAGGLE / "ds"
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "magic-chess-src.tar.gz"
    subprocess.run(["git", "archive", "--format=tar.gz", "--prefix=magic-chess/",
                    "-o", str(archive), "HEAD"], cwd=REPO, check=True)
    print("source snapshot: %.1f MiB" % (archive.stat().st_size / (1 << 20)), flush=True)
    user = account()
    meta = {"title": settings["dataset"], "id": "%s/%s" % (user, settings["dataset"]),
            "licenses": [{"name": "CC0-1.0"}]}
    (out / "dataset-metadata.json").write_text(json.dumps(meta, indent=2))
    return out


def upload(settings):
    directory = package(settings)
    user = account()
    ref = "%s/%s" % (user, settings["dataset"])
    created = kaggle("datasets", "create", "-p", str(directory), check=False)
    if "already in use" in created or "error" in created.lower():
        kaggle("datasets", "version", "-p", str(directory), "-m", "source snapshot")


def write_kernel(name, code, settings, gpu, sources, config):
    directory = KAGGLE / name
    directory.mkdir(parents=True, exist_ok=True)
    user = account()
    body = (KAGGLE / code).read_text().replace("__CONFIG__", json.dumps(config, indent=4))
    (directory / "kernel.py").write_text(body)
    meta = {"id": "%s/%s" % (user, settings[name]), "title": settings[name],
            "code_file": "kernel.py", "language": "python", "kernel_type": "script",
            "is_private": True, "enable_gpu": gpu, "enable_internet": True,
            "dataset_sources": ["%s/%s" % (user, settings["dataset"])],
            "kernel_sources": sources, "competition_sources": []}
    (directory / "kernel-metadata.json").write_text(json.dumps(meta, indent=2))
    return directory


def push(stage, settings):
    user = account()
    source = "/kaggle/input/datasets/%s/%s/magic-chess" % (user, settings["dataset"])
    if stage == "data":
        config = {"source": source, "sha": settings["sha"], "minutes": settings["data_minutes"],
                  "nodes": settings["nodes"], "seed": int(time.time()) % 1000}
        directory = write_kernel("data_kernel", "data_kernel.py", settings, False, [], config)
    elif stage == "train":
        config = {"source": source, "data": "/kaggle/input",
                  "sha": settings["sha"], "features": settings["features"],
                  "minutes": settings["train_minutes"], "batch_size": settings["batch_size"],
                  "epoch_size": settings["epoch_size"], "max_epochs": settings["max_epochs"],
                  "lr": settings["lr"]}
        sources = ["%s/%s" % (user, settings["data_kernel"])]
        directory = write_kernel("train_kernel", "train_kernel.py", settings, True, sources, config)
    elif stage == "gate":
        config = {"source": source, "candidate": "/kaggle/input",
                  "candidate_name": settings["candidate_name"],
                  "games": settings["games"], "nodes": settings["gate_nodes"],
                  "threshold": settings["threshold"]}
        sources = ["%s/%s" % (user, settings["train_kernel"])]
        directory = write_kernel("gate_kernel", "gate_kernel.py", settings, False, sources, config)
    elif stage == "build":
        config = {"source": source, "base": settings["base"],
                  "arch": settings.get("arch", "x86-64-avx2"),
                  "net": "/kaggle/working/magic-chess/src/nn-684d0e60e71d.nnue"}
        directory = write_kernel("build_kernel", "build_kernel.py", settings, False, [], config)
    else:
        raise SystemExit("unknown stage %s" % stage)
    kaggle("kernels", "push", "-p", str(directory))
    return "%s/%s" % (user, settings["%s_kernel" % stage])


def wait(ref, timeout_minutes, poll=60):
    deadline = time.time() + timeout_minutes * 60
    last = None
    while time.time() < deadline:
        text = kaggle("kernels", "status", ref, check=False)
        if text and text != last:
            print("  status:", text.strip(), flush=True)
            last = text
        lowered = (text or "").lower()
        if "complete" in lowered and "error" not in lowered:
            return True
        if "error" in lowered or "cancel" in lowered or "not found" in lowered:
            return False
        time.sleep(poll)
    return False


def fetch(ref, stage):
    out = KAGGLE / "out" / stage
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    kaggle("kernels", "output", ref, "-p", str(out), check=False)
    print("downloaded to", out, sorted(p.name for p in out.iterdir()), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["upload", "push", "wait", "fetch", "pipeline", "status"])
    parser.add_argument("--stage", choices=["data", "train", "gate", "build"])
    parser.add_argument("--timeout", type=float, default=0)
    parser.add_argument("--sha", default=DEFAULTS["sha"])
    parser.add_argument("--features", default=DEFAULTS["features"])
    parser.add_argument("--data-minutes", type=float, default=DEFAULTS["data_minutes"])
    parser.add_argument("--train-minutes", type=float, default=DEFAULTS["train_minutes"])
    parser.add_argument("--nodes", type=int, default=DEFAULTS["nodes"])
    parser.add_argument("--games", type=int, default=DEFAULTS["games"])
    parser.add_argument("--gate-nodes", type=int, default=DEFAULTS["gate_nodes"])
    parser.add_argument("--candidate-name", default=DEFAULTS["candidate_name"])
    parser.add_argument("--threshold", type=float, default=DEFAULTS["threshold"])
    args = parser.parse_args(argv)

    settings = dict(DEFAULTS)
    for key in ("sha", "features", "nodes", "games", "threshold"):
        settings[key] = getattr(args, key)
    settings["data_minutes"] = args.data_minutes
    settings["train_minutes"] = args.train_minutes
    settings["gate_nodes"] = args.gate_nodes
    settings["candidate_name"] = args.candidate_name

    if args.command == "upload":
        upload(settings)
    elif args.command == "push":
        ref = push(args.stage, settings)
        print("pushed", ref, flush=True)
    elif args.command == "status":
        print(kaggle("kernels", "list", "-m", check=False))
    elif args.command == "wait":
        user = account()
        ref = "%s/%s" % (user, settings["%s_kernel" % args.stage])
        ok = wait(ref, args.timeout or 720)
        print("finished" if ok else "did not finish", flush=True)
        return 0 if ok else 1
    elif args.command == "fetch":
        user = account()
        fetch("%s/%s" % (user, settings["%s_kernel" % args.stage]), args.stage)
    elif args.command == "pipeline":
        upload(settings)
        for stage, minutes in (("data", settings["data_minutes"] + 30),
                               ("train", settings["train_minutes"] + 40),
                               ("gate", 120)):
            ref = push(stage, settings)
            ok = wait(ref, minutes)
            fetch(ref, stage)
            if not ok:
                print("stage %s did not finish; stopping" % stage, flush=True)
                return 1
        print("pipeline complete; see kaggle/out", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())