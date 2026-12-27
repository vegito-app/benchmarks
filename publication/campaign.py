"""Rebuild an immutable public catalogue from a completed Nestor campaign."""
import datetime
import json
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from publish_suite import ROOT, ssh, connect, file_hash, digest, gpu_summary, verify_video, verify_cdn


def metric(x):
    if type(x) not in (int, float) or not math.isfinite(x) or x < 0:
        raise ValueError("Invalid metric")
    return x


def prepare(job, fetch, public):
    if not re.fullmatch("job-[a-f0-9]{16}", job):
        raise ValueError("Invalid job")
    data = {"configs": []}
    for i in range(4):
        engine = ("PolyStrata", "llama.cpp CUDA")[i % 2]
        quant = ("UD-Q3_K_XL", "UD-Q4_K_M")[i // 2]
        model = "Qwen4-35B-A3B-"+quant
        row = dict(engine=engine, quant=quant, takes=[])
        data["configs"].append(row)
        for mode in ("agent", "registry"):
            source = json.loads(fetch(f"{i}/{mode}.json").read_bytes())
            if source["model"] != model or source["context"] != 65536 or source["mode"] != mode:
                raise ValueError("Hermes configuration")
            cases = source["cases"]
            if [x["case"] for x in cases] != ["lookup", "chain", "no_tool"]:
                raise ValueError("Incomplete Hermes report")
            if any(c.get("request_failed") for c in cases):
                row[mode+"_unavailable"] = True
            row[mode] = [dict(case=c["case"], passed=c["passed"] is True,
                              seconds=metric(c["seconds"]), calls=len(c["calls"])) for c in cases]
        for n in range(3):
            r = json.loads(fetch(f"{i}/{n}-results.json").read_bytes())
            if (r["error"] or r["model"] != model or r["engine"] != engine
                    or r["quantization"] != quant or len(r["checks"]) != (23 if n else 5)
                    or not all(re.fullmatch("[a-z_]+", k) for k in r["checks"])):
                raise ValueError("Unexpected take")
            data.setdefault("date", datetime.datetime.strptime(r["id"][:8], "%Y%m%d").date().isoformat())
            folder = public / "runs" / f"{job}-{i}-{n}"
            folder.mkdir(parents=True)
            for name in ("demo.mp4", "gpu.csv"):
                fetch(f"{i}/{n}-{name}").rename(folder/name)
            verify_video(folder/"demo.mp4")
            peak, memory = gpu_summary(folder/"gpu.csv")
            take = {k: metric(r[k]) for k in ("ttft_seconds","generation_seconds","observed_rate")}
            take.update(peak=peak, memory=memory, tokens=metric(r["usage"]["completion_tokens"]),
                        checks={k:v=="pass" for k,v in r["checks"].items()},
                        cpu_pct=metric(r["cpu_pct"]), ram_mib=metric(r["ram_mib"]),
                        cached=metric(r["timings"].get("cache_n",r["usage"].get("prompt_tokens_details",{}).get("cached_tokens",0))))
            if r.get("layout") == "quad-v1":
                take["layout"] = "quad-v1"
            row["takes"].append(take)
            (folder/"results.json").write_text(json.dumps(dict(engine=engine,quant=quant,**take),indent=2))
    (public/f"campaign-{job}.json").write_text(json.dumps(data,indent=2))


def publish(job, commit):
    with TemporaryDirectory() as temp:
        base = Path(temp)
        public = base/"public"

        def fetch(name):
            target = base/"staged"
            with target.open("wb") as stream:
                ssh("cat", "--", f"{ROOT}/{job}/{name}", stdout=stream)
            return target

        prepare(job, fetch, public)
        if not commit:
            return
        with connect(base, Path(os.environ["POLY_SFTP_IDENTITY"]).expanduser()) as client, client.open_sftp() as sftp:
            sftp.chdir("/benchmarks")
            for paths in (sorted((public/"runs").glob("*/*")), list(public.glob("campaign-*.json"))):
                hashes = {}
                for path in paths:
                    key = path.relative_to(public).as_posix()
                    if path.parent != public:
                        try:
                            sftp.stat(str(Path(key).parent))
                        except FileNotFoundError:
                            sftp.mkdir(str(Path(key).parent))
                    try:
                        sftp.stat(key)
                    except FileNotFoundError:
                        with sftp.open(key, "wx") as stream, path.open("rb") as source:
                            import shutil
                            shutil.copyfileobj(source, stream)
                    hashes[key] = file_hash(path)
                    with sftp.open(key, "rb") as stream:
                        if digest(stream) != hashes[key]:
                            raise ValueError("SFTP conflict")
                verify_cdn(hashes)
