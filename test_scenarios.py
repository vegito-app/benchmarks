import unittest
from types import SimpleNamespace
import json
from ci.worker import admitted
from hermes_tools import test_case as measure


class Registry:
    def __init__(self):
        self.handlers = {}

    def register(self, name, handler, **kwargs):
        self.handlers[name] = handler


class Scenarios(unittest.TestCase):
    def simulate(self, case, response):
        registry = Registry()
        def factory(**kw):
            self.assertFalse(kw["reasoning_config"]["enabled"])
            opts = kw["request_overrides"]["extra_body"]["chat_template_kwargs"]
            self.assertFalse(opts["enable_thinking"])
            self.assertEqual(opts["reasoning_effort"], "off")
            return SimpleNamespace(valid_tool_names=set(registry.handlers),
                run_conversation=lambda **kw: {"final_response":response(registry.handlers)})
        return measure(case, factory, registry, "local")["passed"]

    def test_chain(self):
        def answer(tools):
            code = json.loads(tools["bench_lookup"]({"box":"B7"}))["code"]
            return json.loads(tools["bench_confirm"]({"code":code}))["receipt"]
        self.assertTrue(self.simulate("chain", answer))

    def test_missing_call(self):
        self.assertFalse(self.simulate("lookup", lambda tools: "bench_lookup(B7)"))

    def test_unnecessary_call(self):
        self.assertFalse(self.simulate("no_tool", lambda tools: tools["bench_lookup"]({"box":"B7"}) and "JADE"))
        self.assertTrue(self.simulate("no_tool", lambda tools: "JADE"))

    def test_only_pinned_workflow(self):
        run = dict(head_sha="abc", status="in_progress", path=".github/workflows/bench.yml",
                   head_repository=dict(full_name="vegito-app/benchmarks"),display_title="Nestor / suite",
                   event="workflow_dispatch", head_branch="main")
        self.assertTrue(admitted(run,"abc","suite"))
        self.assertFalse(admitted(run,"def","suite"))
        self.assertFalse(admitted(dict(run,event="pull_request"),"abc","suite"))
