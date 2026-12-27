"""Start the same local PolyStrata engine with a separate 64K context for Hermes."""
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import time
from urllib.request import urlopen
from hermes_tools import MODEL
from loop import DEFAULT, CODE, interrupt


def gpu():
    value = sp.check_output(["nvidia-smi", "--query-gpu=power.limit", "--format=csv,noheader,nounits"], timeout=8)
    if float(value) != 200:
        raise RuntimeError("200 W required")


def stop(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=45)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def run(root, job):
    if not re.fullmatch("job-[a-f0-9]{16}", job):
        raise ValueError("Invalid job ID")
    out = root / job
    config = json.loads((root / "config.json").read_text())
    args = config["args"]
    args[args.index("--max-context")+1] = "65536"
    cfg = out / "config-agent.json"
    cfg.write_text(json.dumps(config))
    with (root / "bench/relay.lock").open("a") as lock, (out / "agent-server.log").open("w") as log:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gpu()
        if sp.run(["pgrep", "-x", "strata-poly"], stdout=sp.DEVNULL).returncode != 1:
            raise RuntimeError("GPU server busy")
        server = worker = None
        try:
            server = sp.Popen(["bash", CODE / "serve.sh"], env=dict(os.environ, POLY_CONFIG=str(cfg)),
                              cwd=root, stdout=log, stderr=sp.STDOUT)
            deadline = time.monotonic()+1200
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("Agent server failed")
                gpu()
                time.sleep(4)
                try:
                    with urlopen("http://127.0.0.1:18245/health", timeout=2) as res:
                        health = json.load(res)
                except OSError:
                    continue
                if health.get("loaded") and health.get("status") == "ok":
                    if health["model"] != MODEL or health["max_context"] != 65536:
                        raise RuntimeError("Unexpected server configuration")
                    break
            else:
                raise TimeoutError("Agent server")
            print("Agent ready", flush=True)
            worker = sp.Popen([Path.home() / "hermes/.venv/bin/python", CODE / "hermes_tools.py", out / "agent.json"])
            deadline = time.monotonic()+900
            while worker.poll() is None:
                gpu()
                if time.monotonic() > deadline:
                    raise TimeoutError("Agent")
                time.sleep(3)
            return worker.returncode
        finally:
            stop(worker)
            stop(server)
            gpu()


if __name__ == "__main__":
    os.umask(0o077)
    signal.signal(signal.SIGTERM, interrupt)
    sys.exit(run(Path(os.getenv("POLY_ROOT", DEFAULT)).resolve(), sys.argv[1]))
