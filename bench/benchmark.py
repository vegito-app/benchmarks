#!/usr/bin/env python3
import ast
import hashlib
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.request

os.umask(0o077)
base = Path(__file__).resolve().parent
reference = base
url = os.environ.get("POLY_HOST","http://127.0.0.1:18245").rstrip("/")
model = sys.argv[1] if len(sys.argv)>1 else "qwen4:35b-a3b"
lock = (base / "capture.lock").open("a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
run = Path(os.environ["NESTOR_RUN_DIRECTORY"]).resolve() if "NESTOR_RUN_DIRECTORY" in os.environ else Path(tempfile.mkdtemp(prefix=datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ-"), dir=base))
if not run.is_dir(): raise ValueError("Invalid run directory")
print(run, flush=True)
os.chdir(run)
start = time.monotonic()

def save(name, value):
    target = Path(name)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(target)

def status(phase, **data):
    event = dict(phase=phase, elapsed_seconds=round(time.monotonic()-start, 3), utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), **data)
    save("status.json", event)
    with open("timeline.jsonl", "a") as out: print(json.dumps(event,ensure_ascii=False),file=out,flush=True)

def command(*args, **kwargs):
    return sp.check_output(args, timeout=10, text=True, **kwargs).strip()

private_display = os.environ.get("NESTOR_CAPTURE_DISPLAY", ":190")
private = dict(os.environ, DISPLAY=private_display, XAUTHORITY=str(base / "Xauthority"))
visible = dict(os.environ, DISPLAY=os.environ.get("NESTOR_VISIBLE_DISPLAY", ":1"), XAUTHORITY=str(base / "Xauthority"))
log = base / "obs.log"
settings = json.loads((reference / "options.json").read_text())
settings["model"] = model
stock = os.getenv("BENCH_TASK") == "stock"
engine = os.getenv("BENCH_ENGINE", "PolyStrata v0.2.20-poly.18")
prompt_bytes = (reference / ("stock.txt" if stock else "prompt.txt")).read_bytes()
settings["options"]["num_ctx"] = int(os.getenv("BENCH_CTX","4096"))
if stock:
    settings["options"]["num_predict"] = 3072
Path("prompt.txt").write_bytes(prompt_bytes)
if not stock and hashlib.sha256(prompt_bytes).hexdigest() != "0cf1168218f17444cf75bd4621fe241edc25206128eb819b0b622667f339b0bf":
    raise ValueError("Prompt modifié")
prompt = prompt_bytes.decode().rstrip("\n")
save("options.json", settings)
result = dict(layout="quad-v1", id=run.name, model=model, prompt=prompt, parameters=settings, quantization=None,
              generation_seconds=None, ttft_seconds=None, tokens_per_second=None,
              syntax=None, video=None)
error = None
record = False
gpu = None
offset = log.stat().st_size
monitor_done = threading.Event()

def recording_log():
    with log.open() as handle:
        handle.seek(offset)
        return handle.read()

def interrupt(sig, _):
    raise RuntimeError("OBS a arrêté la capture" if sig == signal.SIGUSR1 else "Arrêt ou limite de temps")

samples = []
def monitor():
    while not monitor_done.wait(1):
        try:
            cpu = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
            mem = {x.split(":")[0]:int(x.split()[1]) for x in Path("/proc/meminfo").read_text().splitlines()}
            samples.append((sum(cpu), cpu[3]+cpu[4], (mem["MemTotal"]-mem["MemAvailable"])/1024))
            os.kill(int((base / "obs.pid").read_text()), 0)
            if "Recording Stop" not in recording_log():
                continue
        except ProcessLookupError:
            pass
        os.kill(os.getpid(), signal.SIGUSR1)
        return

for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGUSR1):
    signal.signal(sig, interrupt)

def key(action):
    command("xdotool", "windowfocus", window, env=visible)
    if command("xdotool", "getwindowfocus", env=visible) != window:
        raise RuntimeError("La fenêtre OBS dédiée n’a pas le focus")
    command("xdotool", "keydown", action, env=visible)
    try:
        time.sleep(.25)
    finally:
        command("xdotool", "keyup", action, env=visible)

def wait_marker(marker, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if marker in recording_log():
            return
        time.sleep(.2)
    raise RuntimeError(f"OBS : marqueur absent ({marker})")

try:
    status("preparing")
    with urllib.request.urlopen(url+"/v1/models", timeout=5) as reply:
        assert model in [x["id"] for x in json.load(reply)["data"]]
    result["engine"]=engine
    result["engine_sha256"]=hashlib.sha256((Path(os.environ["POLY_ROOT"])/os.getenv("BENCH_BINARY","build/strata-poly")).read_bytes()).hexdigest()
    result["quantization"]=os.getenv("BENCH_QUANT","UD-Q3_K_XL")
    expected = os.environ.get("NESTOR_EXPECT_QUANT", "Q4_K_M" if model == "qwen4:35b-a3b" else "")
    if expected and result["quantization"] != expected:
        raise RuntimeError("Quantification inattendue")
    window = command("xdotool", "search", "--onlyvisible", "--pid", (base / "obs.pid").read_text().strip(),
                     "--name", "OBS .*Profile: OBSCheck", env=visible).splitlines()[0]
    if "Recording Start" in log.read_text().rsplit("Recording Stop", 1)[-1]:
        raise RuntimeError("OBS enregistre déjà")
    loaded_scene = log.read_text()
    if f"Écran privé {private_display}" not in loaded_scene or "xshm-input: Geometry 1600x900" not in loaded_scene:
        raise RuntimeError("Source OBS privée non confirmée")
    tree = command("xwininfo", "-root", "-tree", env=private)
    for panel in ("nvitop", "nvtop", "btop", "watts"):
        if f'"{panel}"' not in tree:
            raise RuntimeError(f"Volet {panel} absent")
    display = Path("live.txt").resolve()
    display.write_text(f"{engine}  {model}    RTX 2080 Ti  |  200 W\n\n")
    for line in tree.splitlines():
        if re.search(r'"(?:sh|OBS Benchmark gauche)":', line):
            command("xkill", "-id", line.split()[0], env=private)
    with open("terminal.log", "wb") as out:
        sp.Popen(["xterm", "-T", "OBS Benchmark gauche", "-fa", "DejaVu Sans Mono", "-fs", "14",
                  "-geometry", "65x18+0+454", "-b", "6", "-bw", "0", "-bg", "#101820", "-fg", "#edf4fa",
                  "-e", "tail", "-n", "+1", "-f", str(display)],
                 env=private, stdin=sp.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    time.sleep(1)
    if '"OBS Benchmark gauche"' not in command("xwininfo", "-root", "-tree", env=private):
        raise RuntimeError("Volet de génération absent")
    key("F9")
    record = True
    wait_marker("Recording Start", 10)
    wait_marker("Writing file", 5)
    threading.Thread(target=monitor, daemon=True).start()
    with open("gpu.csv", "wb") as out:
        gpu = sp.Popen(["nvidia-smi", "--query-gpu=timestamp,index,name,utilization.gpu,memory.used,memory.total,power.draw,temperature.gpu,power.limit",
                        "--format=csv", "-l", "1"], stdout=out, stdin=sp.DEVNULL)
    status("recording", obs_window=window)
    sp.run(["xwd", "-silent", "-id", window, "-out", "obs-en-cours.xwd"], env=visible, timeout=5, check=False)
    if Path("obs-en-cours.xwd").is_file() and Path("obs-en-cours.xwd").stat().st_size > 0:
        sp.run(["ffmpeg", "-nostdin", "-v", "error", "-i", "obs-en-cours.xwd",
                "-frames:v", "1", "obs-en-cours.png"], timeout=8, check=False)
    if "Recording Stop" in recording_log():
        raise RuntimeError("OBS s’est arrêté avant PolyStrata")
    status("generating")
    payload=dict(model=model, messages=[dict(role="user",content=prompt)],stream=True,temperature=0,seed=42,max_tokens=settings["options"]["num_predict"],chat_template_kwargs={"enable_thinking":False},reasoning_effort="off",stream_options={"include_usage":True})
    if engine=="llama.cpp CUDA":
        payload.pop("reasoning_effort")
        payload["cache_prompt"]=True
    save("request.json",payload)
    request=urllib.request.Request(url+"/v1/chat/completions",json.dumps(payload).encode(),{"Content-Type":"application/json"})
    timings={}
    usage={}
    generation = time.monotonic()
    final = None
    with open("response.txt", "w") as response, open(display, "a") as live, open("polystrata.sse", "wb") as stream, \
         urllib.request.urlopen(request, timeout=3500) as reply:
        for line in reply:
            stream.write(line)
            stream.flush()
            if not line.startswith(b"data:"): continue
            if line[5:].strip()==b"[DONE]":
                final=True
                break
            frame=json.loads(line[5:])
            if frame.get("timings"): timings=frame["timings"]
            if frame.get("usage"): usage=frame["usage"]
            if frame.get("error"):
                raise RuntimeError(frame["error"])
            chunk = (frame.get("choices") or [{}])[0].get("delta",{}).get("content") or ""
            if chunk:
                if result["ttft_seconds"] is None:
                    result["ttft_seconds"] = time.monotonic() - generation
                    status("streaming", ttft_seconds=result["ttft_seconds"])
                response.write(chunk)
                response.flush()
                live.write("".join(c for c in chunk if c in "\n\t" or not unicodedata.category(c).startswith("C")))
                live.flush()
            if frame.get("done"):
                final = frame
    result["generation_seconds"] = time.monotonic() - generation
    if not final or result["ttft_seconds"] is None:
        raise RuntimeError("Flux PolyStrata incomplet ou vide")
    count=usage.get("completion_tokens") or timings.get("predicted_n")
    rate=(count-1)/(result["generation_seconds"]-result["ttft_seconds"]) if count and count>1 else None
    result.update(timings=timings,usage=usage,observed_rate=rate,tokens_per_second=timings.get("predicted_per_second") or rate)
    with open(display,"a") as live:
        print("\n\n",engine,"|",result["tokens_per_second"],"tok/s  |  TTFT",round(result["ttft_seconds"],3),"s",file=live)
    time.sleep(2)
    raw = Path("response.txt").read_text()
    fence = re.fullmatch(r"\s*```(?:python|python3|py)?[^\S\n]*\n(.*?)\n```\s*", raw, flags=re.S | re.I)
    try:
        ast.parse(fence[1] if fence else raw)
        result["syntax"] = dict(valid=True, markdown_removed=bool(fence))
    except SyntaxError as exc:
        result["syntax"] = dict(valid=False, markdown_removed=bool(fence), line=exc.lineno, message=exc.msg)
    status("postroll")
    time.sleep(3)
except Exception as exc:
    error = str(exc)
    print(error, flush=True)
finally:
    monitor_done.set()
    signal.signal(signal.SIGUSR1, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if gpu is not None:
        gpu.terminate()
        try: gpu.wait(timeout=5)
        except sp.TimeoutExpired: gpu.kill(); gpu.wait()
    if record:
        try:
            for attempt in range(3):
                if "Recording Stop" in recording_log():
                    break
                key("F8")
                try:
                    wait_marker("Recording Stop", 10)
                    break
                except RuntimeError:
                    if attempt==2:
                        raise
            match = re.search(r"Writing file '([^']+)'", recording_log())
            source = Path(match[1]).resolve()
            if source.parent != base / "video":
                raise RuntimeError("Chemin de sortie OBS inattendu")
            source.rename("obs-original.mkv")
            sp.run(["ffmpeg", "-nostdin", "-v", "error", "-i", "obs-original.mkv",
                    "-map", "0:v:0", "-c:v", "copy", "-an", "-movflags", "+faststart", "demo.mp4"],
                   timeout=30, check=True)
            result["video"] = json.loads(command("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", "demo.mp4"))
            for name, seek in (("debut", 1), ("fin", max(0, float(result["video"]["format"]["duration"])-1))):
                sp.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(seek), "-i", "demo.mp4",
                        "-frames:v", "1", f"{name}.png"], timeout=10, check=True)
        except Exception as exc:
            error = error or str(exc)
    Path("obs.log").write_text(recording_log())
    if len(samples)>1:
        a,b = samples[0],samples[-1]
        result["cpu_pct"]=round(100*(1-(b[1]-a[1])/max(1,b[0]-a[0])),2)
        result["ram_mib"]=max(s[2] for s in samples)
    result["error"] = error
    save("results.json", result)
    status("error" if error else "complete", error=error, syntax=result["syntax"])

if error: raise SystemExit(1)
