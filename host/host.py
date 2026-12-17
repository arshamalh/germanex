"""Germanex helper. Chrome starts this by itself and talks to it over stdin/stdout
(Chrome "native messaging"): each message is a 4-byte length followed by JSON.

Requests:  {"id", "type": "analyze", "texts": [...]}
           {"id", "type": "lookup", "word", "lemma", "pos", "gender", "number"}
           {"id", "type": "explain", "word", "sentence"}
           {"id", "type": "status"}
Responses: {"id", "ok": true, "result"} or {"id", "ok": false, "error"}
"""

import json
import os
import struct
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from claude_bridge import ClaudeBridge, ClaudeError
from dictionary import Dictionary

HERE = Path(__file__).resolve().parent


class Channel:
    def __init__(self):
        # Keep the real stdout for Chrome; a stray print() must not corrupt it.
        self.input = sys.stdin.buffer
        self.output = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        self.lock = threading.Lock()

    def read(self):
        header = self.input.read(4)
        if len(header) < 4:
            return None
        size = struct.unpack("=I", header)[0]
        return json.loads(self.input.read(size))

    def write(self, message):
        data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
        with self.lock:
            self.output.write(struct.pack("=I", len(data)) + data)
            self.output.flush()


class Host:
    def __init__(self):
        config_file = HERE / "config.json"
        config = json.loads(config_file.read_text()) if config_file.exists() else {}
        self.dictionary = Dictionary(HERE / "dictionary.db")
        self.claude = ClaudeBridge(config.get("claude"), config.get("path"), HERE / "cache.db")
        self._analyzer = None

    def analyze(self, msg):
        if self._analyzer is None:
            from grammar import Analyzer  # slow import; lookups should not wait for it
            self._analyzer = Analyzer()
        return self._analyzer.analyze(msg["texts"])

    def lookup(self, msg):
        return self.dictionary.lookup(
            msg["word"], msg.get("lemma"), msg.get("pos"), msg.get("gender"), msg.get("number"))

    def explain(self, msg):
        return self.claude.explain(msg["word"], msg["sentence"])

    def status(self, msg):
        return {"claude": bool(self.claude.command)}


def main():
    channel = Channel()
    host = Host()
    # One lane per kind of work, so a long page never delays a hover.
    lanes = {
        "analyze": ThreadPoolExecutor(1), "lookup": ThreadPoolExecutor(1),
        "explain": ThreadPoolExecutor(3), "status": ThreadPoolExecutor(1),
    }

    def handle(msg):
        try:
            channel.write({"id": msg["id"], "ok": True, "result": getattr(host, msg["type"])(msg)})
        except BrokenPipeError:
            os._exit(0)
        except ClaudeError as error:
            channel.write({"id": msg["id"], "ok": False, "error": str(error)})
        except Exception as error:
            traceback.print_exc()
            channel.write({"id": msg["id"], "ok": False, "error": f"{type(error).__name__}: {error}"})

    while (msg := channel.read()) is not None:
        if msg.get("type") in lanes:
            lanes[msg["type"]].submit(handle, msg)
        else:
            channel.write({"id": msg.get("id"), "ok": False, "error": "unknown request"})
    os._exit(0)  # Chrome closed the connection; don't wait for work in progress


if __name__ == "__main__":
    main()
