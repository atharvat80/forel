"""Times whole runs of the program, then single events inside it. Never sends a model prompt."""

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

binary = Path(sys.argv[1]).resolve()
finder = binary.with_name("forel-finder")
root = Path(os.environ.get("BENCH_REPO", ".cache/codex")).resolve()


def measure(label, argv, cwd=None, n=11):
    samples = []
    for run in range(n + 1):
        start = time.monotonic_ns()
        result = subprocess.check_output(argv, cwd=cwd, timeout=10)
        elapsed = (time.monotonic_ns() - start) / 1e6
        if run:
            samples.append(elapsed)
    print(
        f"{label:28s}  median {statistics.median(samples):7.2f} ms  "
        f"range {min(samples):7.2f}–{max(samples):7.2f} ms  n={n}"
    )
    return result


def trace(work, size):
    """One replay in a process of its own, so its peak memory is its own too."""
    child = subprocess.Popen([binary, "--trace", work, str(size)], stdout=subprocess.PIPE, text=True)
    said = child.stdout.read()
    child.stdout.close()
    _, status, used = os.wait4(child.pid, 0)
    child.returncode = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else status
    assert child.returncode == 0, (work, size, status)
    found = json.loads(said)
    # Later events are the steady state. The first few fill the caches.
    times = sorted(found["times"])
    found["median"] = statistics.median(times) / 1e3
    found["p95"] = times[min(len(times) - 1, len(times) * 95 // 100)] / 1e3
    found["max"] = times[-1] / 1e3
    found["peak"] = used.ru_maxrss / (1 if sys.platform == "darwin" else 1 / 1024) / 1048576
    return found


# The build records the compiler it used.
stamp = binary.with_name(".tools")
print(" ".join(stamp.read_text().split()[1:3]) if stamp.exists() else "Unknown compiler")

for cols, rows in [(80, 24), (108, 26), (120, 36), (160, 48)]:
    measure(f"Forel snapshot {cols}x{rows}", [binary, "--snapshot", str(cols), str(rows)])

if (root / ".git").exists():
    print(subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=root, text=True).strip())
    git = measure("git ls-files", ["git", "ls-files", "-z"], root)
    blood = measure(
        "Blood bfd --tracked", [finder, "--tracked", "--hidden", "--print0", "--strip-cwd-prefix=always"], root
    )
    assert sorted(git.split(b"\0")) == sorted(blood.split(b"\0")), "Outputs differ, discard comparison"
    print(f"Matched {git.count(bytes([0])):,} tracked paths")
else:
    print("Set BENCH_REPO to a Git checkout to compare tracked-file lookup.")

# Nothing here passes or fails. Compare a size with twice that size: work that
# shows one screen should cost about the same.
print("\nInside the program: one event and its paint, after 5 events of warmup")
COUNTS = [
    "events",
    "paints",
    "painted_bytes",
    "layouts",
    "rows",
    "parses",
    "recuts",
    "resumes",
    "resumed_rows",
    "resumed_bytes",
    "first_text",
    "prepared",
    "requests",
    "wakeups",
    "retained_bytes",
]
for work, unit, size in [
    ("typing", "messages", 1000),
    ("panning", "changed lines", 1000),
    ("restore", "turns", 2000),
    ("restore-preview", "turns", 2000),
    ("restore-full", "turns", 2000),
    # One event is one piece of text added to the reply. Its cost should not
    # follow the length of the reply: compare resumed_bytes with resumes.
    ("streaming", "lines in one reply", 1000),
    ("idle", "messages, one minute", 1000),
]:
    for n in [size, 2 * size, 4 * size]:
        t = trace(work, n)
        print(
            f"{work:15s} {n:6,} {unit:21s}  median {t['median']:8.1f} us  p95 {t['p95']:8.1f} us  "
            f"max {t['max']:8.1f} us  peak {t['peak']:5.1f} MiB"
        )
        print("                " + "  ".join(f"{key} {t[key]:,}" for key in COUNTS if t[key]))
