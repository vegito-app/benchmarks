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

    def test_release_links_and_scores(self):
        from publication.release_notes import notes
        configs = []
        for q in campaign.QUANTS:
            for e in campaign.ENGINES:
                takes = [dict(observed_rate=12.34, checks={k:k!=0 for k in range(n)}) for n in (5,23,23)]
                cases = [dict(passed=True)]*3
                configs.append(dict(engine=e, quant=q, takes=takes, registry=cases, agent=cases))
        md = notes(52117132595, {"configs":configs})
        self.assertIn("index.html#job-0000000c226c5533", md)
        self.assertEqual(md.count("12,3 tok/s · 22/23"),8)
        with self.assertRaises(ValueError):
            notes(1, {"configs":configs[:3]})
