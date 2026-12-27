"""Measure Hermes Webapp directly and via the Nestor proxy, without credentials."""
import argparse
import http.client
import json
import math
import os
from statistics import median
import time


def probe(host, port, authority=None):
    start = time.perf_counter_ns()
    conn = http.client.HTTPConnection(host, port, timeout=4)
    try:
        conn.request("GET", "/api/status", headers={"Host": authority} if authority else {})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Hermes HTTP {response.status}")
        body = json.loads(response.read(65537))
        required, providers = body["auth_required"], body["auth_providers"]
        if type(required) is not bool or not isinstance(providers, list) or (required and not providers):
            raise ValueError("Invalid Hermes status")
        return (time.perf_counter_ns()-start)/1e6, (required, providers)
    finally:
        conn.close()


def run(n):
    direct = ("127.0.0.1", int(os.getenv("HERMES_WEBAPP_PORT", os.getenv("HERMES_DASHBOARD_PORT", "9119"))))
    proxy = (os.getenv("NESTOR_INTERNAL_HOST", "ai-nestor"), 9229,
             os.getenv("HERMES_WEBAPP_PROXY_HOST", "hermes-dashboard.vegito.lab"))
    samples = {"direct": [], "proxy": []}
    for _ in range(n):
        a, status = probe(*direct)
        b, forwarded = probe(*proxy)
        if status != forwarded:
            raise ValueError("Hermes proxy status mismatch")
        samples["direct"].append(a)
        samples["proxy"].append(b)
    return {name: dict(requests=n, median_ms=median(values),
                       p95_ms=sorted(values)[math.ceil(.95*n)-1]) for name, values in samples.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("1..100")
    print(json.dumps(run(args.samples)))
