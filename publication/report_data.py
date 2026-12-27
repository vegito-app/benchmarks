"""Strict, public subset of the local report."""
import json
import math
from publish_suite import MODEL


def build(job, read):
    rows = []
    for name, mode, context in [("tools.json","registry",4096), ("agent.json","agent",65536)]:
        doc = json.loads(read(name))
        expected = {"lookup":["bench_lookup"], "chain":["bench_lookup","bench_confirm"], "no_tool":[]}
        if (doc["model"],doc["mode"],doc["context"]) != (MODEL,mode,context):
            raise ValueError("Wrong model or context")
        if [c["case"] for c in doc["cases"]] != list(expected):
            raise ValueError("Missing tests")
        for case in doc["cases"]:
            calls = expected[case["case"]]
            if (case["calls"] != [dict(name=n,valid=True) for n in calls] or case["passed"] is not True
                    or case["answer_match"] is not True):
                raise ValueError("Tool proof incomplete")
            seconds = float(case["seconds"])
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Invalid duration")
            rows.append(f'<tr><td>{mode} · {context}</td><td>{case["case"]}</td>'
                        f'<td>{" → ".join(calls) or "Aucun appel"}</td><td>Réussi · {seconds:.2f} s</td></tr>')
    return ('<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Hermes · Vegito</title><style>body{background:#10171e;color:#edf4fa;font:16px/1.6 system-ui;'
            'margin:5% auto;padding:16px;max-width:980px}table{width:100%;border-collapse:collapse}'
            'th,td{text-align:left;padding:12px;border-bottom:1px solid #43505c}th,a{color:#7ce6cd}</style>'
            '<a href="index.html">← Benchmarks</a><h1>Hermes · appels d’outils</h1><p>'+MODEL+' · '+job+'</p>'
            '<table><tr><th>Mode et contexte</th><th>Scénario</th><th>Appels validés</th><th>Résultat</th></tr>'
            + "".join(rows) + '</table></html>').encode()
