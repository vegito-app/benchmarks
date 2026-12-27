"""One fixed CI run. Keep workspace and SFTP credentials on the AI Assistant host."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen
from publish_suite import ROOT, ssh, CDN, connect, digest, TemporaryDirectory, os


def publish_report(job):
    # Publish only a report reconstructed from validated metrics. Never send logs or raw HTML.
    from report_data import build
    data = build(job, lambda name: ssh("cat","--",f"{ROOT}/{job}/{name}",stdout=subprocess.PIPE).stdout)
    key = f"{job}.html"
    with TemporaryDirectory() as temp:
        with connect(Path(temp), Path(os.environ["POLY_SFTP_IDENTITY"]).expanduser()) as client, client.open_sftp() as sftp:
            sftp.chdir("/benchmarks")
            try:
                with sftp.open(key, "rb") as f:
                    if f.read() != data:
                        raise ValueError("Existing report differs")
            except FileNotFoundError:
                with sftp.open(key, "wx") as f:
                    f.write(data)
            with sftp.open(key, "rb") as f:
                if f.read() != data:
                    raise ValueError("SFTP mismatch")
    with urlopen(CDN+key, timeout=30) as f:
        if f.status != 200 or f.read() != data:
            raise ValueError("CDN mismatch")
    print(CDN+key, hashlib.sha256(data).hexdigest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=int)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    job = f"job-{args.run:016x}"
    url = f"https://api.github.com/repos/vegito-app/benchmarks/actions/runs/{args.run}"
    for _ in range(360):
        with urlopen(url, timeout=20) as res:
            run = json.load(res)
        if (run["head_sha"] != args.sha or run["path"] != ".github/workflows/bench.yml"
                or run["head_repository"]["full_name"] != "vegito-app/benchmarks"
                or run["event"] not in ("workflow_dispatch", "push")):
            sys.exit("Unexpected source")
        if run["status"] == "completed":
            if run["conclusion"] != "success":
                sys.exit("CI failed")
            ssh("test", "-f", f"{ROOT}/{job}/complete")
            if run["display_title"] == "Nestor / campaign":
                from campaign import publish
                publish(job, args.publish)
                return
            cmd = [sys.executable, Path(__file__).with_name("publish_suite.py"), "--job", job]
            if args.publish:
                cmd.append("--publish-reviewed")
            subprocess.run(cmd, check=True)
            if args.publish:
                publish_report(job)
            return
        time.sleep(60)
    sys.exit("Timeout")


if __name__ == "__main__":
    main()
