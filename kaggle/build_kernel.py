"""Build Magic Chess on the SFNNv19 base and prove it against upstream Stockfish.

Runs on a Kaggle CPU session: no chess is played here beyond the built-in
benchmark, which is deterministic and therefore a bit-exact comparison.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request

CONFIG = json.loads("""__CONFIG__""")

ARCH = CONFIG.get("arch", "x86-64-avx2")
BASE = CONFIG.get("base", "")
REPORT = {}


def run(command, cwd=None, timeout=None, check=True):
    print("$ " + command, flush=True)
    result = subprocess.run(command, shell=True, cwd=cwd, timeout=timeout,
                            capture_output=True, text=True)
    tail = (result.stdout or "") + (result.stderr or "")
    print(tail[-4000:], flush=True)
    if check and result.returncode != 0:
        raise SystemExit("failed: %s" % command)
    return tail


def nodes(text):
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.lower().startswith("nodes searched"):
            return int(line.split(":")[-1].strip())
    return None


def bench(binary, cwd, options):
    script = "".join("setoption name %s value %s\n" % kv for kv in options)
    script += "bench 16 1 13\nquit\n"
    path = os.path.join(cwd, "bench.uci")
    with open(path, "w") as handle:
        handle.write(script)
    out = run("%s < bench.uci" % binary, cwd=cwd, timeout=1800, check=False)
    return nodes(out), out


def main():
    source = CONFIG["source"]
    work = "/kaggle/working"
    ours = os.path.join(work, "magic-chess")
    if os.path.isdir(ours):
        shutil.rmtree(ours)
    shutil.copytree(source, ours)

    net = CONFIG["net"]
    run("python3 scripts/fetch_nnue.py", cwd=ours, timeout=900)
    run("make -j4 build ARCH=%s COMP=gcc" % ARCH, cwd=os.path.join(ours, "src"), timeout=3600)
    binary = os.path.join(ours, "src", "magic-chess")
    if not os.path.isfile(binary):
        raise SystemExit("magic-chess was not produced")
    REPORT["magic_sha256"] = hashlib.sha256(open(binary, "rb").read()).hexdigest()

    # The base the style layer claims to be neutral against, built from the
    # very commit the branch was rebased onto.
    upstream_tar = os.path.join(work, "stockfish.tar.gz")
    url = "https://codeload.github.com/official-stockfish/Stockfish/tar.gz/%s" % BASE
    print("downloading " + url, flush=True)
    urllib.request.urlretrieve(url, upstream_tar)
    upstream = os.path.join(work, "upstream")
    os.makedirs(upstream, exist_ok=True)
    with tarfile.open(upstream_tar) as archive:
        archive.extractall(upstream)
    root = os.path.join(upstream, os.listdir(upstream)[0])
    run("make -j4 build ARCH=%s COMP=gcc" % ARCH, cwd=os.path.join(root, "src"), timeout=3600)
    upstream_binary = os.path.join(root, "src", "stockfish")
    shutil.copy(net, os.path.join(root, "src", os.path.basename(net)))

    reference, _ = bench(upstream_binary, os.path.join(root, "src"), [])
    plain, _ = bench(binary, os.path.join(ours, "src"), [("TalFactor", "0")])
    styled, styled_out = bench(binary, os.path.join(ours, "src"), [])

    REPORT["reference_nodes"] = reference
    REPORT["plain_nodes"] = plain
    REPORT["styled_nodes"] = styled
    REPORT["identical"] = reference is not None and reference == plain
    REPORT["network"] = [line.strip() for line in styled_out.splitlines()
                         if "NNUE evaluation using" in line][:1]
    print("REPORT " + json.dumps(REPORT), flush=True)
    if not REPORT["identical"]:
        raise SystemExit("TalFactor=0 does not match the Stockfish base")


main()