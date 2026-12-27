"""Loopback HTTP baseline for CI. No GPU or generated code."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from http.client import HTTPConnection
from threading import Thread
from time import perf_counter_ns
from statistics import median
import json


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"status":"ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def run():
    with HTTPServer(("127.0.0.1", 0), Health) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        times = []
        try:
            for i in range(110):
                start = perf_counter_ns()
                conn = HTTPConnection(*server.server_address, timeout=5)
                try:
                    conn.request("GET", "/health")
                    reply = conn.getresponse()
                    if reply.status != 200 or json.loads(reply.read()) != {"status": "ok"}:
                        raise ValueError("HTTP mismatch")
                finally:
                    conn.close()
                if i >= 10:
                    times.append((perf_counter_ns()-start)/1e6)
        finally:
            server.shutdown()
            worker.join()
    print(json.dumps(dict(requests=len(times), median_ms=median(times), p95_ms=sorted(times)[94])))


if __name__ == "__main__":
    run()
