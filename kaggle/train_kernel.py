"""Fine-tune the network on a Kaggle GPU kernel.

Reads the binpack produced by the data kernel, deserializes the shipped network,
trains from it, and writes the candidate network to /kaggle/working. Torch with
CUDA is already installed on Kaggle, so only the trainer's own dependencies are
installed here.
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


def run(cmd, cwd=None, check=True):
    print("$", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=cwd, text=True)
    if check and result.returncode != 0:
        raise SystemExit("command failed: %s" % " ".join(cmd))
    return result.returncode


def main():
    started = time.time()
    work = "/tmp/mc"
    repo = prepare_source(CONFIG["source"])
    print("repo:", sorted(os.listdir(repo))[:12], flush=True)
    net = os.path.join(work, "net.nnue")
    run([sys.executable, "scripts/fetch_nnue.py"], cwd=repo)
    shutil.copy(os.path.join(repo, "src", "nn-1a298aa575a0.nnue"), net)

    data = sorted(glob.glob(os.path.join(CONFIG["data"], "**", "*.binpack"),
                       recursive=True),
                  key=os.path.getsize)
    if not data:
        raise SystemExit("no binpack in %s" % CONFIG["data"])
    print("training data:", [(os.path.basename(p), os.path.getsize(p)) for p in data], flush=True)

    trainer = os.path.join(work, "trainer")
    run(["git", "clone", "--quiet", "--filter=blob:none",
         "https://github.com/official-stockfish/nnue-pytorch.git", trainer])
    run(["git", "checkout", "--quiet", CONFIG["sha"]], cwd=trainer)
    run([sys.executable, "-m", "pip", "install", "--quiet", "-r", "requirements.txt"], cwd=trainer)
    # The trainer always builds a TensorBoard logger, and the tensorboard stack
    # in this image cannot be imported alongside this torch build (it fails
    # inside torch.utils.tensorboard), which kills the run before the first
    # step. The trainer only needs a version string and a log directory from
    # that logger, so it is replaced with a stand-in and progress is recorded
    # by the CSV logger instead of patching package versions that torch and
    # numpy then disagree about.
    loggers = os.path.join(trainer, "trainer", "loggers.py")
    text = open(loggers, encoding="utf-8").read()
    text = text.replace("class TensorBoardLogger",
                        "class _UnavailableTensorBoardLogger")
    text += (
        "\n\nclass TensorBoardLogger:  # noqa: F811\n"
        "    \"\"\"Stand-in that records nothing.\"\"\"\n\n"
        "    def __init__(self, logdir):\n"
        "        self.log_dir = logdir\n"
        "        self.version = \"version_0\"\n\n"
        "    def __getattr__(self, name):\n"
        "        def noop(*args, **kwargs):\n"
        "            return None\n\n"
        "        return noop\n"
    )
    open(loggers, "w", encoding="utf-8").write(text)
    run(["bash", "-c", "apt-get install -y -qq libzstd-dev cmake >/dev/null 2>&1 || true"])
    run(["cmake", "-S", "data_loader/cpp", "-B", "build",
         "-DCMAKE_BUILD_TYPE=Release", "-DLIB_COPY_DIR=%s" % trainer], cwd=trainer)
    run(["cmake", "--build", "build", "-j4"], cwd=trainer)

    run([sys.executable, "serialize.py", net, "model.pt",
         "--features", CONFIG["features"]], cwd=trainer)

    budget = max(20.0, CONFIG["minutes"] - (time.time() - started) / 60.0)
    hours, minutes = divmod(int(budget), 60)
    # The trainer spells its options with tyro, and the trainer revision is
    # pinned to the one that matches the network, so optional flags are probed
    # rather than assumed: an unknown flag aborts the run before it starts.
    help_text = subprocess.run([sys.executable, "train.py", "--help"], cwd=trainer,
                               capture_output=True, text=True)
    help_text = (help_text.stdout or "") + (help_text.stderr or "")
    args = [sys.executable, "train.py"] + data + [
        "--features", CONFIG["features"],
        "--resume-from-model", "model.pt",
        "--accelerator", "cuda",
        "--batch-size", str(CONFIG["batch_size"]),
        "--epoch-size", str(CONFIG["epoch_size"]),
        "--max-epochs", str(CONFIG["max_epochs"]),
        "--network-save-period", "10",
        "--default-root-dir", os.path.join(work, "train-out"),
        "--max-time", "00:%02d:%02d:00" % (hours, minutes),
    ]
    if CONFIG.get("lr") and "--lr" in help_text:
        args += ["--lr", str(CONFIG["lr"])]
    if "--num-workers" in help_text:
        args += ["--num-workers", "2"]
    if "--threads" in help_text:
        args += ["--threads", "4"]
    result = run(args, cwd=trainer, check=False)
    print("train exit:", result, flush=True)

    # A four hour budget on a few million positions can overfit, so an earlier
    # point of the same run is kept as well: the gate can then reject the final
    # network without paying for a second training run. The trainer writes one
    # checkpoint every `--network-save-period` epochs, and this revision writes
    # no .nnue of its own, so the checkpoints are what get serialized.
    produced = sorted(glob.glob(os.path.join(work, "train-out", "**", "*.nnue"),
                                recursive=True), key=os.path.getmtime)
    checkpoints = sorted(glob.glob(os.path.join(work, "train-out", "**", "*.ckpt"),
                                   recursive=True), key=os.path.getmtime)
    if produced:
        shutil.copy(produced[-1], "/kaggle/working/candidate.nnue")
        earlier = produced
    else:
        if not checkpoints:
            raise SystemExit("training produced no network")
        run([sys.executable, "serialize.py", checkpoints[-1],
             "/kaggle/working/candidate.nnue"], cwd=trainer)
        earlier = checkpoints
    if len(earlier) >= 3:
        for name, source in (("candidate-early.nnue", earlier[0]),
                             ("candidate-mid.nnue", earlier[len(earlier) // 2])):
            target = os.path.join("/kaggle/working", name)
            if source.endswith(".nnue"):
                shutil.copy(source, target)
            else:
                run([sys.executable, "serialize.py", source, target], cwd=trainer)
    print("networks kept:", sorted(os.path.basename(p) for p in
                                   glob.glob("/kaggle/working/*.nnue")), flush=True)
    print("candidate bytes:", os.path.getsize("/kaggle/working/candidate.nnue"), flush=True)
    with open("/kaggle/working/summary.json", "w") as handle:
        json.dump({"minutes": round((time.time() - started) / 60.0, 1),
                   "sha": CONFIG["sha"], "features": CONFIG["features"]}, handle)


if __name__ == "__main__":
    main()