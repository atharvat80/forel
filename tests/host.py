"""Exercise the real TTY and child-process boundary without making a model call."""

import codecs
import fcntl
import json
import os
import pty
import re
import select
import signal
import struct
import subprocess
import termios
import time
import unicodedata


class Terminal:
    def __init__(self, command, env=None, columns=132, rows=32, cell=(0, 0)):
        self.stay_offline(env)
        self.cell = cell
        self.master, self.slave = pty.openpty()
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.raw = b""
        self.tail = ""
        self.original = termios.tcgetattr(self.slave)
        self.resize(columns, rows)
        self.process = subprocess.Popen(
            command, stdin=self.slave, stdout=self.slave, stderr=self.slave, env=env, close_fds=True
        )
        self.pending = b""
        self.saved = (0, 0)

    @staticmethod
    def stay_offline(env):
        """Word lists count as fresh, so no test run asks GitHub for them."""
        config = (env or {}).get("FOREL_CONFIG")
        if not config or os.path.exists(config + ".words"):
            return
        try:
            os.makedirs(config + ".words")
            with open(config + ".words/state.json", "w") as f:
                json.dump(dict(next=int(time.time()) + 86400), f)
        except OSError:
            pass  # A folder that can't be written to keeps the app offline too.

    def resize(self, columns, rows):
        self.grid = [[" "] * columns for _ in range(rows)]
        # Cells under a picture that was painted at the cursor, by what painted it.
        self.painted = {}
        self.x = self.y = 0
        self.top, self.bottom = 0, rows
        self.last = " "
        size = struct.pack("HHHH", rows, columns, columns * self.cell[0], rows * self.cell[1])
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, size)
        if hasattr(self, "process"):
            self.process.send_signal(signal.SIGWINCH)

    def send(self, data):
        data = data.encode() if isinstance(data, str) else data
        while data:
            data = data[os.write(self.master, data) :]

    def expect(self, text, timeout=6):
        needle = text.encode()
        end = time.monotonic() + timeout
        while needle not in self.pending:
            if not select.select([self.master], [], [], max(0, end - time.monotonic()))[0]:
                raise AssertionError(f"Missing {text!r}. Tail {self.pending[-800:]!r}")
            self.pending += os.read(self.master, 65536)
        before, _, self.pending = self.pending.partition(needle)
        return before

    def __enter__(self):
        return self

    def __exit__(self, exc, *_):
        try:
            if exc:
                self.process.terminate()
            deadline = time.monotonic() + 3
            while self.process.poll() is None and time.monotonic() < deadline:
                self.drain(0.02)
            status = self.process.wait(timeout=0.5)
            while select.select([self.master], [], [], 0)[0]:
                self.drain(0)
            if not exc:
                assert status == 0, status
                # The Darwin line discipline sets PENDIN when returning to canonical mode.
                restored = termios.tcgetattr(self.slave)
                restored[3] &= ~getattr(termios, "PENDIN", 0)
                self.original[3] &= ~getattr(termios, "PENDIN", 0)
                assert restored == self.original, "terminal left in raw mode"
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait()
            os.close(self.master)
            os.close(self.slave)

    # Only the VT operations emitted by Blood's retained-grid encoder.
    # An envelope for tmux has every escape in it doubled.
    escape = re.compile(
        r"\x1b(?:Ptmux;(?:[^\x1b]|\x1b\x1b)*\x1b\\|\[[0-?]*[ -/]*[@-~]|[\]P_].*?(?:\x1b\\|\x07)|[=>78])", re.S
    )
    iterm = re.compile(r"\x1b\]1337;File=inline=1;size=\d+;width=(\d+);height=(\d+);")
    sixel = re.compile(r'\x1bP0;1;0q"1;1;(\d+);(\d+)#')

    def put(self, c):
        if 0 <= self.y < len(self.grid) and 0 <= self.x < len(self.grid[0]):
            self.grid[self.y][self.x] = c
            self.painted.pop((self.x, self.y), None)
        self.x += 2 if unicodedata.east_asian_width(c) in "WF" else 1
        self.last = c

    def paint(self, seq):
        """A picture takes the cells from the cursor on, until something else is written there."""
        cells = self.iterm.match(seq)
        pixels = self.sixel.match(seq)
        if cells:
            w, h = int(cells[1]), int(cells[2])
        elif pixels:
            w, h = (-(-int(n) // size) for n, size in zip(pixels.groups(), self.cell))
        else:
            return
        assert self.x + w <= len(self.grid[0]) and self.y + h < len(self.grid), "the picture would scroll the screen"
        for y in range(h):
            for x in range(w):
                self.painted[self.x + x, self.y + y] = seq

    def control(self, seq):
        if seq == "\x1b7":
            self.saved = (self.x, self.y)
        elif seq == "\x1b8":
            self.x, self.y = self.saved
        elif seq[1] in "]P":
            self.paint(seq)
        if not seq.startswith("\x1b[") or seq.startswith(("\x1b[?", "\x1b[>")):
            return
        args = seq[2:-1].split(";")
        vals = [int(x) if x.isdigit() else 0 for x in args] + [0]
        op, n = seq[-1], vals[0] or 1
        if op in "Hf":
            self.y, self.x = n - 1, (vals[1] or 1) - 1
        elif op == "G":
            self.x = n - 1
        elif op == "d":
            self.y = n - 1
        elif op == "C":
            self.x += n
        elif op == "D":
            self.x = max(0, self.x - n)
        elif op == "A":
            self.y = max(0, self.y - n)
        elif op == "B":
            self.y += n
        elif op == "r":
            self.top = n - 1
            self.bottom = vals[1] or len(self.grid)
            self.x = self.y = 0
        elif op in "ST":
            h = self.bottom - self.top
            n = min(n, h)
            if n > 0:
                region = self.grid[self.top : self.bottom]
                blank = [[" "] * len(self.grid[0]) for _ in range(n)]
                self.grid[self.top : self.bottom] = region[n:] + blank if op == "S" else blank + region[:-n]
        elif op == "b":
            for _ in range(n):
                self.put(self.last)
        elif op in "KX" and 0 <= self.y < len(self.grid):
            row = self.grid[self.y]
            for j in range(self.x, len(row) if op == "K" else min(len(row), self.x + n)):
                row[j] = " "
                self.painted.pop((j, self.y), None)
        elif op == "J" and vals[0] == 2:
            for row in self.grid:
                row[:] = [" "] * len(row)
            self.painted.clear()

    def drain(self, timeout=0.03):
        if not select.select([self.master], [], [], timeout)[0]:
            return
        data = os.read(self.master, 65536)
        self.raw += data
        text = self.tail + self.decoder.decode(data)
        i = 0
        while i < len(text):
            c = text[i]
            if c == "\x1b":
                token = self.escape.match(text, i)
                if not token:
                    break
                self.control(token.group())
                i = token.end()
                continue
            if c == "\r":
                self.x = 0
            elif c == "\n":
                self.y += 1
            elif c == "\b":
                self.x = max(0, self.x - 1)
            elif c >= " " and not unicodedata.combining(c):
                self.put(c)
            i += 1
        self.tail = text[i:]

    def screen(self):
        return "\n".join("".join(row).rstrip() for row in self.grid)

    def settle(self, quiet=0.012, limit=0.25):
        """Read until the output pauses, so no check sees half a repaint.

        Blood marks no frame boundaries. A spinner or a noisy tool may never
        pause for long, so `limit` bounds the wait.
        """
        self.drain()
        end = time.monotonic() + limit
        while time.monotonic() < end and (self.tail or select.select([self.master], [], [], quiet)[0]):
            self.drain(quiet)
        return self.screen()

    # Only the row that says what is running has these, next to its button.
    running = re.compile(r"(?:^|\s{2,})(?:\S+ Stop|Stop|Force stop|Force|Esc Skip)(?:\s{2,}|\s*$)|Stopping….*Stopping")
    states = ("Stopping", "Connecting", "Disconnected", "Waiting for you", "Force stop", " Stop", "Esc Skip")

    @classmethod
    def busy(cls, screen):
        """Whether the controls, rather than the conversation, show work or a wait."""
        rows = screen.split("\n")
        prompts = [i for i, row in enumerate(rows) if "› " in row or row.rstrip().endswith("›")]
        if not prompts:
            return any(word in screen for word in cls.states)
        last = prompts[-1]
        fixed = rows[:1] + rows[last + 1 :]
        if any(word in row for row in fixed for word in cls.states):
            return True
        above = rows[max(1, last - 14) : last]
        return any(cls.running.search(row) or "Disconnected    /copy" in row for row in above)

    def idle(self, absent="", timeout=4):
        """Wait until the conversation has focus and nothing is running."""
        end = time.monotonic() + timeout
        ended = False
        while time.monotonic() < end and not ended:
            # Look once more at what the app wrote just before it ended.
            ended = self.process.poll() is not None
            screen = self.settle()
            narrow = len(self.grid[0]) < 60 and "\n  ›" in screen
            ready = narrow or "Ctrl-P commands" in screen or re.search("↵ (Send|Run|Insert)", screen)
            if ready and not self.busy(screen) and (not absent or absent not in screen):
                return screen
        raise AssertionError(f"Expected an idle conversation, excluding {absent!r}\n{self.screen()}")

    def see(self, text, absent="", timeout=4):
        end = time.monotonic() + timeout
        ended = False
        while time.monotonic() < end and not ended:
            # Look once more at what the app wrote just before it ended.
            ended = self.process.poll() is not None
            screen = self.settle()
            if text in screen and (not absent or absent not in screen):
                return screen
        raise AssertionError(f"Expected {text!r}, excluding {absent!r}\n{self.screen()}\n{self.tail[-80:]!r}")

    def until(self, check, timeout=4):
        """Wait for a whole frame that passes. See `settle`."""
        end = time.monotonic() + timeout
        ended = False
        while time.monotonic() < end and not ended:
            # Look once more at what the app wrote just before it ended.
            ended = self.process.poll() is not None
            screen = self.settle()
            if check(screen):
                return screen
        raise AssertionError(f"The screen never settled\n{self.screen()}")

    def turn(self, showing=""):
        """Give a request the keyboard once its card is there."""
        offers = ("Allow once", "Decline", "↵ Next", "↵ Send", "Esc Skip", "Esc Later")
        screen = self.until(lambda s: showing in s and any(k in s for k in offers))
        if "Ctrl-X q to" in screen:
            self.send("\x18q")
            screen = self.until(lambda s: "Ctrl-X q to" not in s)
        return screen

    def answer(self, keys, showing=""):
        self.turn(showing)
        for key in [keys] if isinstance(keys, (str, bytes)) else keys:
            self.send(key)
            time.sleep(0.35)

    def click(self, x, y):
        self.send(f"\x1b[<0;{x + 1};{y + 1}M\x1b[<0;{x + 1};{y + 1}m")
