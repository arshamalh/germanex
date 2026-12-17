"""Talks to the installed helper exactly the way Chrome does. Run by install.sh."""

import json
import struct
import subprocess
from pathlib import Path

RUN = Path(__file__).resolve().parent.parent / "host" / "run.sh"
SENTENCE = "Anna legt das Buch mit der Brille in die Tasche."
EXPECTED = {"Buch": "Acc", "Brille": "Dat", "Tasche": "Acc"}


def main():
    proc = subprocess.Popen([str(RUN)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(**msg):
        data = json.dumps({"id": 1, **msg}).encode()
        proc.stdin.write(struct.pack("=I", len(data)) + data)
        proc.stdin.flush()
        size = struct.unpack("=I", proc.stdout.read(4))[0]
        reply = json.loads(proc.stdout.read(size))
        assert reply["ok"], reply
        return reply["result"]

    word = ask(type="lookup", word="Tasche", lemma="Tasche", pos="NOUN")
    assert (word["article"], word["meanings"]) == ("die", ["bag", "pocket"]), word
    tokens = ask(type="analyze", texts=[SENTENCE])[0]
    cases = {SENTENCE[t[0]:t[1]]: t[4] for t in tokens if t[4] in ("Acc", "Dat")}
    assert cases == EXPECTED, cases
    proc.stdin.close()
    proc.wait(timeout=10)
    print("Helper check passed.")


if __name__ == "__main__":
    main()
