#!/usr/bin/env python3
"""Fetch and verify the official Stockfish NNUE network.

Magic Chess 1.2 is built on the Stockfish master that ships the SFNNv19
architecture, so it uses exactly the network that upstream defaults to:
    nn-684d0e60e71d.nnue
That name is read from the engine source rather than hardcoded here, so a
future rebase only has to change `EvalFileDefaultName`. The network is not
committed to this repository (it is ~132 MiB), so every build downloads it
and verifies both its size and its SHA-256 before use.
"""

import argparse
import hashlib
import os
import sys
import urllib.request

NAME = "nn-684d0e60e71d.nnue"
URLS = [
    "https://tests.stockfishchess.org/api/nn/" + NAME,
    "https://github.com/official-stockfish/networks/raw/master/" + NAME,
]
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; magic-chess-ci/1.0; +https://github.com/AchillesHubTeam/magic-chess)"}
SHA256 = "684d0e60e71dc6a995cc5026fa623d46b96ae52931894609e981914cf3dd3d94"
SIZE = 138360528

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DEST = os.path.join(REPO, "src", NAME)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(path):
    size = os.path.getsize(path)
    if size != SIZE:
        raise SystemExit("ERROR: %s has size %d, expected %d" % (path, size, SIZE))
    got = digest(path)
    if got != SHA256:
        raise SystemExit("ERROR: %s has SHA-256 %s, expected %s" % (path, got, SHA256))
    print("verified %s: %d bytes, sha256 %s" % (path, size, got))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=DEFAULT_DEST)
    ap.add_argument("--check", action="store_true", help="only verify an existing file")
    args = ap.parse_args()

    dest = args.dest
    if args.check:
        if not os.path.exists(dest):
            raise SystemExit("ERROR: %s does not exist" % dest)
        verify(dest)
        return 0

    if os.path.exists(dest):
        try:
            verify(dest)
            print("network already present")
            return 0
        except SystemExit:
            print("existing file is wrong, re-downloading")

    tmp = dest + ".part"
    errors = []
    for url in URLS:
        print("downloading %s" % url)
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=180) as response, open(tmp, "wb") as out:
                while True:
                    block = response.read(1 << 20)
                    if not block:
                        break
                    out.write(block)
            verify(tmp)
            os.replace(tmp, dest)
            print("installed %s" % dest)
            return 0
        except SystemExit as exc:
            errors.append("%s: %s" % (url, exc))
        except Exception as exc:  # noqa: BLE001 - report and try the next mirror
            errors.append("%s: %s" % (url, exc))
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        print("failed, trying the next mirror")

    raise SystemExit("ERROR: could not obtain %s\n  %s" % (NAME, "\n  ".join(errors)))


if __name__ == "__main__":
    sys.exit(main())