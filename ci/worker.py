"""Nestor-side broker. Only a pinned GitHub workflow can request local recipes."""
from pathlib import Path
import json
import os
import re
import subprocess as sp
import sys
import time
from urllib.request import urlopen

CODE = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("POLY_ROOT", "/workspaces/ai-nestor/.containers/nestor/benchmarks/poly-real"))
API = "https://api.github.com/repos/vegito-app/benchmarks/actions/runs/"
CONTAINER = "nestor-benchmarks"


def admitted(run, sha, scenario):
    return (run["head_sha"] == sha and run["status"] == "in_progress"
            and run["path"] == ".github/workflows/bench.yml"
            and run["head_repository"]["full_name"] == "vegito-app/benchmarks"
            and run["display_title"] == "Nestor / " + scenario
            and ((run["event"] == "workflow_dispatch" and run["head_branch"] == "main")
                 or (run["event"] == "push" and run["head_branch"] == "feat/polystrata-nestor"
                     and "[nestor]" in run["head_commit"]["message"])))


def inside(*args):
    return sp.check_output(["docker", "exec", CONTAINER, *args], timeout=10)


def main(sha):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Pin a reviewed commit")
    sock = Path(f"/run/user/{os.getuid()}/docker.sock")
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = "unix://" + str(sock) if sock.is_socket() else "tcp://127.0.0.1:2375"
    if "name=rootless" not in json.loads(sp.check_output(["docker","info","--format","{{json .SecurityOptions}}"])):
        raise RuntimeError("rootless required")
    while True:
        time.sleep(10)
        try:
            request = inside("sh","-c","head -c 100 /tmp/bench-request 2>/dev/null || true").decode("ascii").strip()
            match = re.fullmatch(r"([0-9]{1,14}) (hermes|polystrata|suite|campaign)", request)
            if not match:
                continue
            number, scenario = match.groups()
            with urlopen(API + number, timeout=12) as res:
                run = json.load(res)
            if not admitted(run, sha, scenario):
                raise ValueError("Untrusted workflow")
            job = f"job-{int(number):016x}"
            with (ROOT / (job+".claim")).open("x") as claim:
                claim.write(sha)
            print("Accepted", number, job, scenario, flush=True)
            inside("rm","-f","/tmp/bench-request")
            for _ in range(240):
                if sp.run(["pgrep","-x","strata-poly"], stdout=sp.DEVNULL).returncode == 1:
                    break
                time.sleep(10)
            rc = sp.call(["make", scenario], cwd=CODE, env=dict(os.environ, BENCH_JOB=job))
            inside("sh","-c",'printf "%s" "$1" > "/tmp/bench-status-$2"', "sh", str(rc), number)
            print("Finished", job, rc, flush=True)
        except (OSError, ValueError, KeyError, sp.SubprocessError) as err:
            print(type(err).__name__, flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
