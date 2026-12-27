import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import loop


class LoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "bench").mkdir()

    @patch("loop.time.sleep")
    @patch("loop.cycle")
    def test_schedule(self, cycle, sleep):
        loop.repeat(self.root, 3, 120)
        self.assertEqual(cycle.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        sleep.assert_called_with(120)

    @patch("loop.cycle", side_effect=RuntimeError)
    def test_failure(self, cycle):
        with self.assertRaises(RuntimeError):
            loop.repeat(self.root, 4, 10)
        cycle.assert_called_once()

    @patch("loop.cycle")
    def test_exclusion(self, cycle):
        cycle.side_effect = lambda root: loop.repeat(root, 1, 0)
        with self.assertRaises(BlockingIOError):
            loop.repeat(self.root, 1, 0)


class PairTests(unittest.TestCase):
    def test_pair_with_stubbed_hardware(self):
        import json
        import os
        import runpy
        import sys
        import subprocess
        import io
        import socket
        import urllib.request
        from contextlib import ExitStack
        import signal
        with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
            root = Path(d).resolve()
            (root / "bench").mkdir()
            (root / "build").mkdir()
            (root / "build/strata-poly").touch()
            stack.callback(os.chdir, Path.cwd())
            stack.callback(os.umask, os.umask(0o077))
            stack.callback(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
            name = "job-0123456789abcdef"
            stack.enter_context(patch.dict(os.environ, POLY_ROOT=str(root)))
            stack.enter_context(patch.object(sys, "argv", ["pair.py", name]))
            stack.enter_context(patch.object(socket, "socket"))
            stack.enter_context(patch("time.sleep"))
            stack.enter_context(patch.object(subprocess, "run")).return_value.returncode = 1
            stack.enter_context(patch.object(subprocess, "check_output",
                side_effect=lambda cmd, **kw: "200" if cmd[0]=="nvidia-smi" else "rootless"))
            stack.enter_context(patch.object(urllib.request, "urlopen", return_value=io.BytesIO(
                b'{"loaded":true,"status":"ok","model":"Qwen4-35B-A3B-UD-Q3_K_XL","max_context":4096}')))
            from unittest.mock import Mock
            server = Mock()
            server.poll.return_value = None
            ids = iter([123, 124])

            def launch(cmd, stdout, **kwargs):
                if cmd[1].name == "serve.sh":
                    stdout.close()
                    return server
                pid = next(ids)
                folder = root / "bench/runs" / f"20261227T000000Z-{pid}"
                (folder / "test").mkdir(parents=True)
                (folder / "summary.json").write_text(json.dumps([
                    dict(phase="complete", run="test", all_tests_passed=True)]))
                (folder / "test/gpu.csv").write_text("power.limit\n200 W\n")
                with stdout:
                    print(folder, file=stdout)
                proc = Mock(pid=pid, returncode=0)
                proc.poll.return_value = 0
                return proc
            stack.enter_context(patch.object(subprocess, "Popen", side_effect=launch))
            data = runpy.run_path(str(loop.CODE / "pair.py"))
            data["lock"].close()
            server.terminate.assert_called_once()
            self.assertEqual(len(json.loads((root / name / "ready.json").read_text())["suites"]), 2)


class HermesTests(unittest.TestCase):
    @patch("hermes_bench.probe")
    def test_proxy(self, probe):
        import hermes_bench
        probe.side_effect = [(1, True), (2, True), (3, True), (4, True)]
        self.assertEqual(hermes_bench.run(2)["proxy"]["median_ms"], 3)
        probe.side_effect = [(1, True), (2, False)]
        with self.assertRaises(ValueError):
            hermes_bench.run(1)
