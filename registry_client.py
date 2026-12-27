"""Small-context baseline. Uses the real Hermes registry, without the agent loop."""
import json
from urllib.request import Request, urlopen


class RegistryClient:
    def __init__(self, *, model, base_url, **kw):
        from tools.registry import registry
        self.registry = registry
        self.valid_tool_names = set(registry.get_tool_names_for_toolset("bench_safe"))
        self.tools = [dict(type="function", function=registry.get_entry(n).schema)
                      for n in sorted(self.valid_tool_names)]
        self.model, self.url = model, base_url + "/chat/completions"

    def run_conversation(self, *, user_message, system_message):
        messages = [dict(role="system", content=system_message), dict(role="user", content=user_message)]
        for _ in range(5):
            body = dict(model=self.model, tools=self.tools, messages=messages, temperature=0,
                        max_tokens=384, chat_template_kwargs={"enable_thinking": False}, stream=False)
            req = Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urlopen(req, timeout=180) as response:
                msg = json.load(response)["choices"][0]["message"]
            if not msg.get("tool_calls"):
                return dict(final_response=msg.get("content"))
            messages.append(msg)
            for call in msg["tool_calls"]:
                fn = call["function"]
                if fn["name"] not in self.valid_tool_names:
                    return dict(error="unknown tool")
                args = json.loads(fn["arguments"])
                if not isinstance(args, dict):
                    return dict(error="invalid arguments")
                result = self.registry.dispatch(fn["name"], args)
                messages.append(dict(role="tool", tool_call_id=call["id"], content=result))
        return dict(error="iteration limit")
