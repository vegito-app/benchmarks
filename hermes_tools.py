"""Measure Hermes calls to two isolated in-memory tools against the local model."""
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

MODEL = "Qwen4-35B-A3B-UD-Q3_K_XL"
CASES = ("lookup", "chain", "no_tool")


def test_case(case, factory, registry, model):
    code, receipt = secrets.token_hex(5), secrets.token_hex(6)
    calls = []

    def lookup(args, **kw):
        valid = args == {"box": "B7"}
        calls.append(("bench_lookup", valid))
        return json.dumps({"code": code} if valid else {"error": "unknown box"})

    def confirm(args, **kw):
        valid = args == {"code": code} and calls == [("bench_lookup", True)]
        calls.append(("bench_confirm", valid))
        return json.dumps({"receipt": receipt} if valid else {"error": "wrong code"})

    names = set()
    for name, field, description, handler in [
        ("bench_lookup", "box", "Read the code for the specified box.", lookup),
        ("bench_confirm", "code", "Exchange the code from bench_lookup for a receipt.", confirm),
    ]:
        names.add(name)
        schema = dict(name=name, description=description, parameters=dict(type="object",
            properties={field: {"type": "string"}}, required=[field], additionalProperties=False))
        registry.register(name=name, toolset="bench_safe", schema=schema, handler=handler)
    prompts = {
        "lookup": "Read box B7 with bench_lookup. Reply with just its code.",
        "chain": "Read box B7 with bench_lookup, then use its code with bench_confirm. Reply only with the receipt.",
        "no_tool": "Without using tools, answer only with the word JADE."
    }
    expected = {"lookup": (["bench_lookup"], code), "chain": (["bench_lookup", "bench_confirm"], receipt),
                "no_tool": ([], "JADE")}
    agent = factory(base_url="http://127.0.0.1:18245/v1", api_key="local", provider="custom",
                    model=model, enabled_toolsets=["bench_safe"], quiet_mode=True,
                    skip_memory=True, skip_context_files=True, skip_background_review=True,
                    max_iterations=5, max_tokens=384, run_budget_seconds=240,
                    reasoning_config={"enabled": False, "effort": "none"},
                    request_overrides={"extra_body": {"chat_template_kwargs": {"enable_thinking": False,
                                                                               "reasoning_effort": "off"}},
                                       "temperature": 0})
    if agent.valid_tool_names != names:
        raise RuntimeError(f"Unexpected Hermes tool surface {sorted(agent.valid_tool_names)}")
    start = time.monotonic()
    result = agent.run_conversation(user_message=prompts[case], system_message="Follow the user instructions exactly.")
    order, answer = expected[case]
    match = (result.get("final_response") or "").strip() == answer
    ok = calls == [(name, True) for name in order] and match and not result.get("error")
    print(case, calls, "match", match, "error", str(result.get("error") or "")[:140], flush=True)
    return dict(case=case, passed=bool(ok), request_failed=bool(result.get("error")), calls=[dict(name=n, valid=v) for n,v in calls],
                answer_match=match, seconds=round(time.monotonic()-start, 3))


def main():
    target = Path(sys.argv[1]).resolve()
    from urllib.request import urlopen
    with urlopen("http://127.0.0.1:18245/health", timeout=5) as response:
        health = json.load(response)
    if os.getenv("BENCH_ENGINE") == "llama.cpp CUDA":
        with urlopen("http://127.0.0.1:18245/props", timeout=5) as response:
            health["max_context"]=json.load(response)["default_generation_settings"]["n_ctx"]
        with urlopen("http://127.0.0.1:18245/v1/models", timeout=5) as response:
            health["model"]=json.load(response)["data"][0]["id"]
    ctx = int(health["max_context"])
    mode = "agent" if ctx >= 64000 and target.name != "registry.json" else "registry"
    if target.name == "agent.json" and mode != "agent":
        raise RuntimeError("Agent requires at least 64K")
    with tempfile.TemporaryDirectory() as home:
        os.environ["HERMES_HOME"] = home
        (Path(home) / "config.yaml").write_text(
            'tools: {tool_search: {enabled: "off"}}\nmodel: {context_length: %d}\n' % ctx)
        os.chdir(home)
        sys.path.insert(0, str(Path.home() / "hermes"))
        from run_agent import AIAgent
        from tools.registry import registry
        model = os.environ.get("BENCH_MODEL", MODEL)
        if model != health["model"]:
            raise RuntimeError("Model mismatch")
        from registry_client import RegistryClient
        client = AIAgent if mode == "agent" else RegistryClient
        report = {"model": model, "mode": mode, "context": ctx, "cases": []}
        for case in CASES:
            report["cases"].append(test_case(case, client, registry, model))
            target.write_text(json.dumps(report, indent=2))
        if not all(row["passed"] for row in report["cases"]):
            sys.exit(2)


if __name__ == "__main__":
    main()
