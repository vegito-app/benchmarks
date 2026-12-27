#!/usr/bin/env python3
"""Polystrata: serial execution, local artifacts, no LLM supervision."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import subprocess as sp
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parent
os.umask(0o077)

def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

def write(path, obj):
    tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+"\n")
    tmp.replace(path)

def http(host, path, timeout=5):
    with urllib.request.urlopen(host.rstrip("/")+path, timeout=timeout) as response:
        return json.load(response)

def output(args, timeout=10):
    return sp.check_output(args, timeout=timeout, text=True).strip()

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def event(run, phase, **extra):
    with (run/"runner-timeline.jsonl").open("a") as out:
        print(json.dumps(dict(utc=utc(), phase=phase, **extra),ensure_ascii=False),file=out)
    write(run/"runner-status.json",dict(phase=phase,utc=utc(),**extra))

def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=45)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()

def invoke(args, run, prefix, env, timeout=None, sample=False):
    with (run/f"{prefix}.stdout.log").open("w") as out, (run/f"{prefix}.stderr.log").open("w") as err:
        proc = sp.Popen(args, cwd=BASE, stdout=out, stderr=err, env=env)
        deadline = time.monotonic()+timeout if timeout else None
        try:
            while proc.poll() is None:
                if deadline and time.monotonic()>deadline:
                    raise TimeoutError(prefix)
                if sample:
                    try:
                        models = http(env["POLY_HOST"], "/v1/models", 2).get("data",[])
                        with (run/"runtime.jsonl").open("a") as f:
                            print(json.dumps(dict(utc=utc(),models=models)),file=f)
                    except (OSError,ValueError):
                        pass
                try: proc.wait(timeout=2 if sample else 1)
                except sp.TimeoutExpired: pass
            if proc.returncode:
                raise RuntimeError(f"{prefix} exit {proc.returncode}")
        finally:
            stop(proc)

def xml_report(run, checks):
    suite = ET.Element("testsuite",name="http",tests=str(len(checks)),
                       failures=str(sum(x!="pass" for x in checks.values())))
    for name,value in checks.items():
        case=ET.SubElement(suite,"testcase",name=name)
        if value!="pass":
            ET.SubElement(case,"failure",message=str(value))
    ET.ElementTree(suite).write(run/"test-results.xml",encoding="utf-8",xml_declaration=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",action="append",required=True)
    parser.add_argument("--repeat",type=int,default=1)
    parser.add_argument("--timeout",type=int,default=3600)
    parser.add_argument("--host",default=os.environ.get("POLY_HOST","http://127.0.0.1:18245"))
    args=parser.parse_args()
    if args.repeat<1 or args.timeout<1: parser.error("Positive repeat and timeout required")
    with (BASE/"suite.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        env=dict(os.environ,POLY_HOST=args.host, NESTOR_CAPTURE_DISPLAY=os.environ.get("NESTOR_CAPTURE_DISPLAY",":190"))
        env.setdefault("NESTOR_TEST_DOCKER_HOST","tcp://127.0.0.1:2375")
        known={x["id"]:dict(x,details={"quantization_level":env.get("BENCH_QUANT","UD-Q3_K_XL")}) for x in http(args.host,"/v1/models")["data"]}
        assert float(output(["nvidia-smi","--query-gpu=power.limit","--format=csv,noheader,nounits"]))==200
        for model in args.model:
            if model not in known: parser.error(f"Model unavailable: {model}")
        # Docker tests must never run on the lab host.
        docker_host=env["NESTOR_TEST_DOCKER_HOST"]
        if docker_host not in ("tcp://127.0.0.1:2375",f"unix:///run/user/{os.getuid()}/docker.sock"):
            parser.error("Select the Nestor rootless Docker endpoint")
        security=json.loads(output(["docker","-H",docker_host,"info","--format","{{json .SecurityOptions}}"]))
        if "name=rootless" not in security: parser.error("Docker daemon is not rootless")
        output(["docker","-H",docker_host,"image","inspect","--format","{{.Id}}","python:3.12-alpine"])
        files=("stock.txt","stock_cases.py","runner.py","benchmark.py","studio.sh","panels.sh","check.sh","check_http.py","prompt.txt","options.json")
        version={name:digest(BASE/name) for name in files}
        suite=Path(os.environ["POLY_ROOT"])/"bench/runs"/(dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")+f"-{os.getpid()}")
        suite.mkdir(parents=True)
        print(suite,flush=True)
        write(suite/"suite.json",dict(models=args.model,repeat=args.repeat,hashes=version,started=utc(),status="running"))
        studio=None
        summary=[]
        try:
            with (suite/"studio-launch.log").open("w") as log:
                studio=sp.Popen(["bash","studio.sh"],cwd=BASE,env=env,stdout=log,stderr=sp.STDOUT)
                startup_wall=time.time()
                deadline=time.monotonic()+90
                while time.monotonic()<deadline:
                    if studio.poll() is not None: raise RuntimeError("OBS startup failed")
                    obs_log=BASE/"obs.log"
                    if (BASE/"obs.pid").is_file() and obs_log.is_file() and obs_log.stat().st_mtime >= startup_wall-1 and "xshm-input: Geometry 1600x900" in obs_log.read_text(errors="replace") and "Écran privé "+env["NESTOR_CAPTURE_DISPLAY"] in obs_log.read_text(errors="replace"):
                        break
                    time.sleep(.5)
                else: raise TimeoutError("OBS startup")
                time.sleep(2)
                for model in args.model:
                    for repeat in range(1,args.repeat+1):
                        safe="".join(c if c.isascii() and (c.isalnum() or c in "_-") else "-" for c in model)[:100]
                        run=suite/f"{suite.name}-{safe}-{repeat:03d}"
                        run.mkdir()
                        print(run,flush=True)
                        write(run/"manifest.json",dict(model=known[model],runner_hashes=version,repeat=repeat,started=utc(),engine_commit=env.get("BENCH_REV","1d358f5cc985e559ff9ec0517c23836cb659e4a5"),parameters=dict(json.loads((BASE/"options.json").read_text()),model=model),prompt_sha256=version["stock.txt" if env.get("BENCH_TASK")=="stock" else "prompt.txt"],loaded_before=http(args.host,"/v1/models").get("data",[])))
                        write(run/"environment.json",dict(kernel=platform.release(),architecture=platform.machine(),python=platform.python_version(),gpu=output(["nvidia-smi","--query-gpu=name,driver_version,memory.total","--format=csv"]),docker_security=security))
                        event(run,"capture")
                        try:
                            invoke([sys.executable,"benchmark.py",model],run,"capture",dict(env,NESTOR_RUN_DIRECTORY=str(run),NESTOR_EXPECT_QUANT=known[model]["details"]["quantization_level"]),args.timeout,True)
                            event(run,"validate")
                            invoke(["bash","check.sh",str(run)],run,"tests",env,120)
                            checks=json.loads((run/"checks.json").read_text())
                            xml_report(run,checks)
                            result=json.loads((run/"results.json").read_text())
                            result["checks"]=checks
                            result["all_tests_passed"]=len(checks)==(23 if env.get("BENCH_TASK")=="stock" else 5) and all(x=="pass" for x in checks.values())
                            write(run/"results.json",result)
                            write(run/"artifact-hashes.json",{p.name:digest(p) for p in run.iterdir() if p.is_file() and p.name not in ("runner-status.json","runner-timeline.jsonl","artifact-hashes.json")})
                            event(run,"complete",all_tests_passed=result["all_tests_passed"])
                            summary.append(dict(run=run.name,phase="complete",all_tests_passed=result["all_tests_passed"],tokens_per_second=result.get("tokens_per_second")))
                        except Exception as exc:
                            event(run,"error",error=str(exc))
                            summary.append(dict(run=run.name,phase="error",error=str(exc)))
                            # Stop on infrastructure error. Keep partial artifacts.
                            raise
        finally:
            if studio: stop(studio)
            write(suite/"summary.json",summary)
            write(suite/"suite.json",dict(models=args.model,repeat=args.repeat,hashes=version,finished=utc(),status="complete" if len(summary)==len(args.model)*args.repeat and all(x["phase"]=="complete" for x in summary) else "error"))

if __name__=="__main__":
    def interrupted(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    main()
