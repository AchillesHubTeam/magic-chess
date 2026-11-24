"""Minimal, robust UCI engine driver shared by the tests and the match runner.

Standard library only. One reader thread per engine feeds a queue, so the
caller can wait for a specific line with a timeout on every platform.
"""

import queue
import re
import subprocess
import threading
import time


class EngineError(RuntimeError):
    pass


class Engine:
    def __init__(self, path, timeout=180.0, cwd=None):
        self.path = path
        self.timeout = timeout
        self.lines = []
        self.proc = subprocess.Popen(
            [path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            cwd=cwd,
        )
        self._q = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self):
        try:
            for line in self.proc.stdout:
                self._q.put(line.rstrip("\r\n"))
        finally:
            self._q.put(None)

    def send(self, cmd):
        self.lines.append(">>> " + cmd)
        try:
            self.proc.stdin.write(cmd + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError) as exc:
            raise EngineError("cannot write to engine: %s" % exc)

    def expect(self, predicate, what, timeout=None):
        timeout = self.timeout if timeout is None else timeout
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise EngineError("timeout waiting for %s" % what)
            try:
                line = self._q.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                continue
            if line is None:
                raise EngineError("engine exited while waiting for %s" % what)
            self.lines.append(line)
            if predicate(line):
                return line

    def expect_token(self, token, timeout=None):
        return self.expect(lambda l: l.strip() == token, repr(token), timeout)

    def uci(self):
        self.send("uci")
        self.expect(lambda l: l.strip() == "uciok", "uciok")

    def isready(self, timeout=180.0):
        self.send("isready")
        self.expect(lambda l: l.strip() == "readyok", "readyok", timeout)

    def setoption(self, name, value):
        self.send("setoption name %s value %s" % (name, value))

    def apply_options(self, options):
        for name, value in options.items():
            self.setoption(name, value)

    def newgame(self):
        self.send("ucinewgame")
        self.isready()

    def position(self, fen=None, moves=None):
        if fen is None or fen == "startpos":
            cmd = "position startpos"
        else:
            cmd = "position fen " + fen
        if moves:
            cmd += " moves " + " ".join(moves)
        self.send(cmd)

    def go_perft(self, depth):
        self.send("go perft %d" % depth)
        line = self.expect(lambda l: l.startswith("Nodes searched:"), "perft result")
        return int(line.split(":", 1)[1].strip())

    def search(self, go_cmd="go depth 12", timeout=None):
        """Runs one search and returns (bestmove, last mainline info line)."""
        self.send(go_cmd)
        best = self.expect(lambda l: l.startswith("bestmove"), "bestmove", timeout)
        infos = [l for l in self.lines if l.startswith("info ") and " pv " in l]
        move = best.split()[1] if len(best.split()) > 1 else ""
        if move in ("(none)", "0000"):
            move = ""
        return move, (infos[-1] if infos else "")

    def bestmove(self, fen, moves, go_cmd, timeout=None):
        self.position(fen, moves)
        return self.search(go_cmd, timeout)[0]

    def quit(self):
        try:
            if self.proc.poll() is None:
                self.send("quit")
                self.proc.wait(timeout=15)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def parse_score(info_line):
    m = re.search(r"score (cp|mate) (-?\d+)", info_line)
    return (m.group(1), int(m.group(2))) if m else None


def parse_depth(info_line):
    m = re.search(r"\bdepth (\d+)", info_line)
    return int(m.group(1)) if m else None