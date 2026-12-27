import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import campaign
from bench.stock_cases import reservations


class Campaign(unittest.TestCase):
    def test_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model = "Qwen4-35B-A3B-UD-Q3_K_XL"
            cfg = dict(args=["--model", str(root/(model+".gguf")), "--max-context", "4096"])
            (root/"config.json").write_text(json.dumps(cfg))
            for quant in campaign.QUANTS:
                name = model.replace("UD-Q3_K_XL",quant)
                (root/(name+".gguf")).touch()
                for engine in campaign.ENGINES:
                    with patch.dict("os.environ", DOCKER_HOST="tcp://127.0.0.1:2375"):
                        cmd, env = campaign.recipe(root,root,engine,quant)
                    self.assertEqual(env["BENCH_MODEL"],name)
                    self.assertEqual(env["DISPLAY"],":1")
                    self.assertEqual(env["BENCH_CTX"],"65536")
                    if engine.startswith("llama"):
                        self.assertIn(str(root/(name+".gguf")),cmd)
                    else:
                        self.assertEqual(json.loads((root/"config.json").read_text())["model_name"], name)
                    (root/"config.json").write_text(json.dumps(cfg))

    def test_checks(self):
        self.assertEqual(len({case[0] for case in reservations()}),18)
        self.assertEqual(campaign.TASKS,("echo","stock","stock"))
