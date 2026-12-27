#!/usr/bin/env python3
"""Stage two PolyStrata takes. Remote writes require --publish-reviewed."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from uuid import uuid4

from sftp_support import connect, digest
from origin import latest_index
BUCKET = os.getenv("POLY_GCS_BUCKET")

ROOT = os.environ.get("POLY_SOURCE_ROOT", "")
CDN = os.environ.get("POLY_CDN_BASE", "")
MODEL = "Qwen4-35B-A3B-UD-Q3_K_XL"
PROMPT = "0cf1168218f17444cf75bd4621fe241edc25206128eb819b0b622667f339b0bf"
PRIVATE = ("results.json", "checks.json", "runner-status.json", "gpu.csv",
           "demo.mp4", "artifact-hashes.json", "prompt.txt")
PUBLIC = ("demo.mp4", "gpu.csv", "results.json")
CHECKS = dict.fromkeys(("health", "echo", "invalid", "unknown", "unknown_post"), "pass")
GPU_FIELDS = ("timestamp", "index", "name", "utilization.gpu [%]", "memory.used [MiB]",
              "memory.total [MiB]", "power.draw [W]", "temperature.gpu", "power.limit [W]")


def ssh(command, *args, **kwargs):
    return subprocess.run(
        ["ssh", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=10",
         os.environ["POLY_SSH_ALIAS"], shlex.join((command, *args))], check=True, **kwargs)


def stage(job, local):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", job):
        raise ValueError("Invalid job name")
    ready = json.loads(ssh("cat", "--", f"{ROOT}/{job}/ready.json", stdout=subprocess.PIPE).stdout)
    suites = suite_names(ready)
    (local / "ready.json").write_text(json.dumps(ready))
    for suite in suites:
        directory = f"{ROOT}/bench/runs/{suite}"
        names = ssh("find", directory, "-mindepth", "1", "-maxdepth", "1", "-type", "d",
                    "-printf", "%f\n", stdout=subprocess.PIPE, text=True).stdout.splitlines()
        take = take_name(suite, names)
        output = local / suite / take
        output.mkdir(parents=True)
        for name in PRIVATE:
            with (output / name).open("wb") as stream:
                ssh("cat", "--", f"{directory}/{take}/{name}", stdout=stream)


def suite_names(ready):
    names = ready["suites"]
    if (not isinstance(names, list) or len(names) != 2 or names[0] == names[1]
            or any(not isinstance(n, str) or not re.fullmatch(r"\d{8}T\d{6}Z-\d+", n) for n in names)):
        raise ValueError("Expected two distinct suite IDs")
    return names


def take_name(suite, names):
    expected = f"{suite}-{MODEL}-001"
    if names != [expected]:
        raise ValueError(f"{suite}: expected exactly one matching take")
    return expected


def file_hash(path):
    with path.open("rb") as stream:
        return digest(stream)


def gpu_summary(path):
    with path.open(newline="") as stream:
        rows = csv.reader(stream, skipinitialspace=True)
        if tuple(next(rows)) != GPU_FIELDS:
            raise ValueError("Unexpected GPU CSV columns")
        readings = []
        for stamp, index, name, util, used, total, draw, temp, limit in rows:
            if (not re.fullmatch(r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\.\d+", stamp)
                    or not index.isdecimal() or name != "NVIDIA GeForce RTX 2080 Ti"
                    or limit != "200.00 W" or not re.fullmatch(r"\d+(?:\.\d+)? W", draw)
                    or not re.fullmatch(r"\d+ %", util) or not re.fullmatch(r"\d+ MiB", used)
                    or not re.fullmatch(r"\d+ MiB", total) or not temp.isdecimal()):
                raise ValueError("Unexpected GPU sample or power limit")
            readings.append((float(draw.split()[0]), int(used.split()[0])))
    if not readings:
        raise ValueError("GPU samples missing")
    return max(r[0] for r in readings), max(r[1] for r in readings)


def boxes(data, start, end):
    while start < end:
        if end - start < 8:
            raise ValueError("Truncated MP4 header")
        size = int.from_bytes(data[start:start + 4], "big")
        kind = data[start + 4:start + 8]
        header = 8
        if size == 1:
            header = 16
            size = int.from_bytes(data[start + 8:start + 16], "big")
        elif size == 0:
            size = end - start
        if size < header or start + size > end:
            raise ValueError("Truncated MP4 box")
        yield kind, start + header, start + size
        start += size


def verify_video(path):
    data = path.read_bytes()
    top = list(boxes(data, 0, len(data)))
    if not any(kind == b"ftyp" for kind, _, _ in top) or not any(
            kind == b"mdat" and end > start for kind, start, end in top):
        raise ValueError("MP4 header or media data missing")
    handlers = []
    tracks = 0
    for kind, start, end in top:
        if kind != b"moov":
            continue
        for kind, start, end in boxes(data, start, end):
            if kind != b"trak":
                continue
            tracks += 1
            for kind, start, end in boxes(data, start, end):
                if kind == b"mdia":
                    for kind, start, end in boxes(data, start, end):
                        if kind == b"hdlr" and end - start >= 12:
                            handlers.append(data[start + 8:start + 12])
    if tracks != 1 or handlers != [b"vide"]:
        raise ValueError("Expected one video track and no other MP4 tracks")


def prepare(local, output):
    entries = []
    for order, suite in enumerate(suite_names(json.loads((local / "ready.json").read_text()))):
        take = take_name(suite, sorted(p.name for p in (local / suite).iterdir() if p.is_dir()))
        source = local / suite / take
        artifacts = json.loads((source / "artifact-hashes.json").read_text())
        for name in ("results.json", "checks.json", "gpu.csv", "demo.mp4", "prompt.txt"):
            if file_hash(source / name) != artifacts[name]:
                raise ValueError(f"Hash mismatch: {take}/{name}")
        status = json.loads((source / "runner-status.json").read_text())
        result = json.loads((source / "results.json").read_text())
        options = dict(num_ctx=4096, seed=42, temperature=0, num_predict=1536)
        parameters = dict(model=MODEL, stream=True, think=False, options=options)
        if (status.get("phase") != "complete" or status.get("all_tests_passed") is not True
                or result.get("error") is not None or result.get("all_tests_passed") is not True
                or result.get("id") != take or result.get("model") != MODEL
                or result.get("quantization") != "UD-Q3_K_XL" or result.get("parameters") != parameters
                or artifacts["prompt.txt"] != PROMPT or result.get("checks") != CHECKS
                or json.loads((source / "checks.json").read_text()) != CHECKS):
            raise ValueError(f"Unsuccessful or incompatible take: {take}")
        peak, memory = gpu_summary(source / "gpu.csv")
        verify_video(source / "demo.mp4")
        measures = {key: result[key] for key in ("generation_seconds", "ttft_seconds", "tokens_per_second")}
        if any(type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in measures.values()):
            raise ValueError("Invalid performance figures")
        digest_engine = result["engine_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest_engine):
            raise ValueError("Invalid engine hash")
        cache = result["timings"]["cache_n"]
        if type(cache) is not int or cache < 0 or (cache == 0) != (order == 0):
            raise ValueError("Expected an initial take followed by a warm take")
        data = dict(id=take, model=MODEL, engine="PolyStrata", engine_sha256=digest_engine,
                    parameters=parameters, quantization="UD-Q3_K_XL", **measures,
                    checks=CHECKS, all_tests_passed=True, error=None, power_limit_W=200,
                    peak_sample_W=peak, peak_memory_MiB=memory, gpu="RTX 2080 Ti",
                    display=":1", video_sha256=artifacts["demo.mp4"], timings={"cache_n": cache})
        target = output / "runs" / take
        target.mkdir(parents=True)
        for name in ("demo.mp4", "gpu.csv"):
            shutil.copyfile(source / name, target / name)
        (target / "results.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        label = ("Première génération", "À chaud")[order]
        entries.insert(0, dict(title=f"PolyStrata · {MODEL} · {label}",
                               date=f"{suite[:4]}-{suite[4:6]}-{suite[6:8]}",
                               summary=f"RTX 2080 Ti · 200 W · {measures['tokens_per_second']:g} tok/s · 5/5 tests HTTP",
                               data=f"runs/{take}/results.json", video=f"runs/{take}/demo.mp4"))
    return entries


def read_remote(sftp, name):
    with sftp.open(name, "rb") as stream:
        return stream.read()


def upload(sftp, name, path):
    with sftp.open(name, "wx") as remote, path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            remote.write(block)


def index_bytes(sftp):
    if BUCKET:
        return latest_index(BUCKET)[0]
    return read_remote(sftp, "index.json")


def deploy(sftp, output, entries):
    old = index_bytes(sftp)
    index = json.loads(old)
    rows = index["runs"]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Invalid remote index")
    objects = {}
    missing = []
    additions = []
    for entry in entries:
        previous = [row for row in rows if row.get("video") == entry["video"]
                    or row.get("data") == entry["data"]]
        if previous and previous != [entry]:
            raise ValueError("Conflicting index entry")
        if not previous:
            additions.append(entry)
        folder = entry["data"].rsplit("/", 1)[0]
        for name in PUBLIC:
            key = f"{folder}/{name}"
            path = output / key
            objects[key] = file_hash(path)
            try:
                with sftp.open(key, "rb") as stream:
                    if digest(stream) != objects[key]:
                        raise ValueError(f"Divergent remote object: {key}")
            except FileNotFoundError:
                if previous:
                    raise ValueError(f"Missing indexed remote object: {key}")
                missing.append(key)
    for folder in dict.fromkeys(key.rsplit("/", 1)[0] for key in missing):
        try:
            sftp.stat(folder)
        except FileNotFoundError:
            sftp.mkdir(folder)
    for key in missing:
        upload(sftp, key, output / key)
    for key, expected in objects.items():
        with sftp.open(key, "rb") as stream:
            if digest(stream) != expected:
                raise ValueError(f"Remote hash mismatch: {key}")
    current = old
    if additions:
        index["runs"] = additions + rows
        current = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
        # Recheck the latest generation before replacing the index. Use a single publisher.
        staged = f".index-{uuid4().hex}.tmp"
        with sftp.open(staged, "wx") as stream:
            stream.write(current)
        try:
            if read_remote(sftp, staged) != current or index_bytes(sftp) != old:
                raise ValueError("Index changed or staged bytes differ")
            sftp.posix_rename(staged, "index.json")
        except Exception:
            sftp.remove(staged)
            raise
    if index_bytes(sftp) != current:
        raise ValueError("Remote index verification failed")
    objects["index.json"] = hashlib.sha256(current).hexdigest()
    return objects


def verify_cdn(objects):
    import time
    for attempt in range(6):
        pending = {}
        for key, expected in objects.items():
            try:
                with urlopen(CDN + key, timeout=15) as response:
                    if response.status != 200 or digest(response) != expected:
                        pending[key] = "HTTP status or SHA-256 mismatch"
            except OSError as exc:
                pending[key] = str(exc)
        if not pending:
            return True
        if BUCKET and list(pending) == ["index.json"]:
            data, link = latest_index(BUCKET)
            if hashlib.sha256(data).hexdigest() == objects["index.json"]:
                print("Six CDN files verified. CDN index pending, verified origin:", link)
                return False
        objects = {key: objects[key] for key in pending}
        if attempt < 5:
            time.sleep(10)
    raise ValueError(f"CDN verification failed: {pending}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--job")
    source.add_argument("--offline", type=Path)
    parser.add_argument("--publish-reviewed", action="store_true",
                        help="Enable writes after reviewing both clips for private content")
    args = parser.parse_args()
    if args.job and not ROOT.startswith("/"):
        parser.error("Set POLY_SOURCE_ROOT to the absolute poly-real directory")
    if args.publish_reviewed and (not CDN.startswith("https://") or not CDN.endswith("/")):
        parser.error("Set POLY_CDN_BASE to the HTTPS collection URL ending in /")
    if args.offline and args.publish_reviewed:
        parser.error("--offline cannot publish")
    with TemporaryDirectory() as temp:
        base = Path(temp)
        local = base / "private"
        if args.job:
            local.mkdir()
            stage(args.job, local)
        else:
            local = args.offline
        output = base / "public"
        entries = prepare(local, output)
        print(json.dumps(entries, indent=2, ensure_ascii=False), flush=True)
        if args.publish_reviewed:
            with connect(base, Path(os.environ["POLY_SFTP_IDENTITY"]).expanduser()) as client, client.open_sftp() as sftp:
                sftp.chdir("/benchmarks")
                objects = deploy(sftp, output, entries)
            if verify_cdn(objects):
                print("Verified 7 public objects on CDN")


if __name__ == "__main__":
    main()
