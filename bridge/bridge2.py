import os
import sys
import threading
import time

import requests

DEFAULT_URL = ""

TIMEOUTS = (4.0, 10.0)


def resolve_url(argv):
    for index, item in enumerate(argv):
        if item in ("--url", "-u") and index + 1 < len(argv):
            return argv[index + 1].strip()
    env = os.environ.get("MC_URL", "").strip()
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "bridge_url.txt")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            text = handle.read().strip()
        if text:
            return text
    return DEFAULT_URL.strip()


def out(text):
    sys.stdout.write(text)
    sys.stdout.flush()


def err(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def main(argv):
    url = resolve_url(argv).rstrip("/")
    if not url:
        err("bridge: no URL, set DEFAULT_URL or MC_URL or bridge_url.txt")
        return 2
    if not url.startswith("http"):
        url = "http://" + url

    session = requests.Session()
    adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    stop = threading.Event()

    def reader():
        failures = 0
        while not stop.is_set():
            try:
                response = session.get(url + "/read", params={"timeout": 0.5}, timeout=TIMEOUTS)
                if response.ok and response.text:
                    out(response.text)
                failures = 0
            except Exception:
                failures += 1
                time.sleep(min(0.05 * failures, 1.0))

    threading.Thread(target=reader, daemon=True).start()

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            session.post(url + "/uci", data={"cmd": line}, timeout=TIMEOUTS)
        except Exception as error:
            err("bridge: %s" % error)
        if line == "quit":
            break

    stop.set()
    time.sleep(0.1)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    sys.exit(main(sys.argv[1:]))
