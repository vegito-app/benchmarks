"""One serial comparison in Nestor Full. No publication credentials here."""
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess as sp
import sys
import time
from urllib.request import urlopen

from agent_run import gpu, stop
from hermes_bench import run as web
from loop import CODE, DEFAULT, interrupt

HOST = "http://127.0.0.1:18245"
ENGINES = {
    "PolyStrata": ("build/strata-poly", "1d358f5cc985e559ff9ec0517c23836cb659e4a5"),
    "llama.cpp CUDA": ("compare/build/bin/llama-server", "3c13a6e30951f860e91391cc898ed1407daa3c73"),
}
QUANTS = ("UD-Q3_K_XL", "UD-Q4_K_M")
TASKS = ("echo", "stock", "stock")


def fetch(route):
    with urlopen(HOST + route, timeout=4) as response:
        return json.load(response)


def recipe(root, out, engine, quant):
    binary, rev = ENGINES[engine]
    model = "Qwen4-35B-A3B-" + quant
    cfg = json.loads((root / "config.json").read_text())
    args = cfg["args"]
    idx = args.index("--model") + 1
    args[idx] = args[idx].replace("UD-Q3_K_XL", quant)
    if not Path(args[idx]).is_file() or model not in Path(args[idx]).name:
        raise ValueError("Missing GGUF")
    args[args.index("--max-context")+1] = "65536"
    cfg["model_name"] = model
    path = out / "config.json"
    path.write_text(json.dumps(cfg))
    env = dict(os.environ, POLY_ROOT=str(root), POLY_HOST=HOST, POLY_CONFIG=str(path),
               DISPLAY=":1", NESTOR_VISIBLE_DISPLAY=":1", NESTOR_CAPTURE_DISPLAY=":190",
               BENCH_MODEL=model, BENCH_ENGINE=engine, BENCH_QUANT=quant, BENCH_BINARY=binary,
               BENCH_CTX="65536", BENCH_REV=rev, NESTOR_TEST_DOCKER_HOST=os.environ["DOCKER_HOST"])
    if engine == "PolyStrata":
        return ["bash", CODE / "serve.sh"], env
    env["LLAMA_ARG_LOG_VERBOSITY"] = "4"  # CUDA buffer placement is logged at TRACE.
    env["LD_LIBRARY_PATH"] = str(root / "cuda/lib") + ":" + env.get("LD_LIBRARY_PATH", "")
    return [root / binary, "-m", args[idx], "-a", model, "-c", "65536", "-np", "1",
            "--host", "127.0.0.1", "--port", "18245", "--jinja", "-ctk", "q8_0",
            "-ctv", "q8_0", "-fa", "on", "--fit", "on", "--fit-target", "768",
            "--fit-ctx", "65536"], env


def run_child(command, env, log, server, allowed=(0,)):
    with log.open("w") as stream:
        child = sp.Popen(command, env=env, stdout=stream, stderr=sp.STDOUT)
        try:
            deadline = time.monotonic()+1800
            while child.poll() is None:
                gpu()
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Server stopped or benchmark timeout")
                time.sleep(3)
            if child.returncode not in allowed:
                raise RuntimeError(f"Failed {log}")
        finally:
            stop(child)


def measure(root, out, engine, quant):
    out.mkdir()
    cmd, env = recipe(root, out, engine, quant)
    print(out.name, engine, quant, flush=True)
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 18245))
    gpu()
    with (out / "server.log").open("w") as log:
        server = sp.Popen(cmd, cwd=root, env=env, stdout=log, stderr=sp.STDOUT)
        try:
            deadline = time.monotonic()+1500
            while time.monotonic() < deadline:
                gpu()
                if server.poll() is not None:
                    raise RuntimeError("Engine failed to start")
                time.sleep(5)
                try:
                    health = fetch("/health")
                    if health.get("status") != "ok" or not health.get("loaded", True):
                        continue
                    if fetch("/v1/models")["data"][0]["id"] != env["BENCH_MODEL"]:
                        raise ValueError("Wrong model")
                    if engine == "PolyStrata":
                        ctx = health["max_context"]
                    else:
                        ctx = fetch("/props")["default_generation_settings"]["n_ctx"]
                        if not re.search(r"CUDA0.*model buffer size\s*=\s*[1-9]", (out/"server.log").read_text(errors="replace")):
                            raise ValueError("CUDA offload not confirmed")
                    if int(ctx) != 65536:
                        raise ValueError("Unexpected context")
                    break
                except OSError:
                    continue
            else:
                raise TimeoutError("Engine loading")
            for n, task in enumerate(TASKS):
                print("OBS", n, task, flush=True)
                output = out / f"obs{n}.log"
                run_child([sys.executable, CODE/"bench/runner.py", "--model", env["BENCH_MODEL"]],
                          dict(env, BENCH_TASK=task), output, server)
                take = Path(output.read_text().splitlines()[1])
                if take.parent.parent != root/"bench/runs":
                    raise ValueError("Unexpected take")
                for name in ("results.json", "gpu.csv", "demo.mp4"):
                    os.link(take/name, out/f"{n}-{name}")
            for mode in ("registry", "agent"):
                print("Hermes", mode, flush=True)
                run_child([Path.home()/"hermes/.venv/bin/python", CODE/"hermes_tools.py", out/f"{mode}.json"],
                          env, out/f"{mode}.log", server, (0, 2))
        finally:
            stop(server)
            gpu()


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, interrupt)
    root = Path(os.getenv("POLY_ROOT", DEFAULT)).resolve()
    job = os.getenv("BENCH_JOB") or "job-"+secrets.token_hex(8)
    if not re.fullmatch("job-[a-f0-9]{16}", job) or not os.getuid():
        raise ValueError("Invalid job or user")
    sock = Path(f"/run/user/{os.getuid()}/docker.sock")
    os.environ["DOCKER_HOST"] = "unix://"+str(sock) if sock.is_socket() else "tcp://127.0.0.1:2375"
    os.environ.pop("DOCKER_CONTEXT", None)
    with (root/"bench/relay.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gpu()
        out = root/job
        out.mkdir()
        print(out, flush=True)
        # Do not measure while the initial CUDA build and GGUF verification run.
        deadline = time.monotonic()+5400
        while not all((root/binary).is_file() for binary,_ in ENGINES.values()) or not all(
                Path("/workspaces/ai/huggingface", "Qwen4-35B-A3B-"+q,
                     f"Qwen4-35B-A3B-{q}-00002-of-00002.gguf").is_file() for q in QUANTS):
            gpu()
            if time.monotonic() > deadline:
                raise TimeoutError("Missing server or model")
            time.sleep(20)
        (out/"web.json").write_text(json.dumps(web(10)))
        for i, quant in enumerate(QUANTS):
            for j, engine in enumerate(ENGINES):
                measure(root, out/str(i*2+j), engine, quant)
        (out/"complete").touch()


if __name__ == "__main__":
    main()
