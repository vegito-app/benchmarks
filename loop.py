"""One cycle starts PolyStrata, measures two passes and releases the GPU."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import time

CODE = Path(__file__).resolve().parent
DEFAULT = "/workspaces/ai-nestor/.containers/nestor/benchmarks/poly-real"


def cycle(root):
    job = os.getenv("BENCH_JOB") or "job-" + secrets.token_hex(8)
    import re
    if not re.fullmatch(r"job-[a-f0-9]{16}", job):
        raise ValueError("Invalid job")
    print(time.strftime("%FT%T"), job, root / (job + ".log"), flush=True)
    with (root / (job + ".log")).open("xb") as log:
        proc = subprocess.Popen([sys.executable, "-I", "-u", CODE / "pair.py", job],
                                cwd=root, env=dict(os.environ, POLY_ROOT=str(root)),
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            if proc.wait():
                raise SystemExit(f"Échec du cycle, consulter {log.name}")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
    ready = root / job / "ready.json"
    for suite in json.loads(ready.read_text())["suites"]:
        print((root / "bench/runs" / suite / "summary.json").read_text(), flush=True)
    print("Prêt pour publication", ready, flush=True)


def repeat(root, count, pause):
    with (root / "bench/loop.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for i in range(count):
            if i:
                time.sleep(pause)
            cycle(root)


def interrupt(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=1)
    parser.add_argument("--pause", type=int, default=60, help="secondes entre cycles")
    parser.add_argument("--root", type=Path, default=Path(os.getenv("POLY_ROOT", DEFAULT)))
    args = parser.parse_args()
    if args.cycles < 1 or args.pause < 0:
        parser.error("cycles >= 1, pause >= 0")
    root = args.root.resolve()
    for name in ("config.json", "build/strata-poly", "tools/bin/python", "src/terminal", "bench"):
        if not (root / name).exists():
            parser.error(f"Runtime PolyStrata incomplet, absent {root / name}")
    signal.signal(signal.SIGTERM, interrupt)
    try:
        repeat(root, args.cycles, args.pause)
    except BlockingIOError:
        sys.exit("Une boucle est déjà active")
    except KeyboardInterrupt:
        sys.exit(130)
