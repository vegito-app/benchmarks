"""Generate a standalone HTML result from an existing job, with no network access."""
from html import escape
import json
import os
from pathlib import Path
import re
import sys
from loop import DEFAULT


def render(folder):
    rows = []
    def add(*cells):
        rows.append("<tr>" + "".join("<td>"+escape(str(c))+"</td>" for c in cells)+"</tr>")
    for suite in json.loads((folder/"ready.json").read_text())["suites"]:
        if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9]+", suite):
            raise ValueError("Invalid suite")
        base = folder.parent/"bench/runs"/suite
        summary, = json.loads((base/"summary.json").read_text())
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", summary["run"]):
            raise ValueError("Invalid run")
        r = json.loads((base/summary["run"]/"results.json").read_text())
        add("PolyStrata", "À chaud" if r["timings"]["cache_n"] else "Premier passage",
            f'{r["tokens_per_second"]} tok/s · {r["ttft_seconds"]:.3f} s avant le premier token',
            "5/5 HTTP" if r["all_tests_passed"] else "Échec")
    if (folder/"web.json").exists():
        for key, stats in json.loads((folder/"web.json").read_text()).items():
            add("Hermes Webapp",key,f'Médiane {stats["median_ms"]:.2f} ms',f'{stats["requests"]} requêtes')
    for name in ("tools.json","agent.json"):
        if (folder/name).exists():
            doc = json.loads((folder/name).read_text())
            for case in doc["cases"]:
                add(f'Hermes {doc["mode"]} · {doc["context"]}', case["case"],
                    " → ".join(c["name"] for c in case["calls"]) or "Aucun appel",
                    "Réussi" if case["passed"] else "Échec")
    title = "Benchmarks · " + escape(folder.name)
    return ('<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>'+title+'</title><style>body{background:#10171e;color:#edf4fa;font:16px/1.6 system-ui;'
            'margin:5% auto;padding:16px;max-width:980px}table{width:100%;border-collapse:collapse}'
            'th,td{text-align:left;padding:12px;border-bottom:1px solid #43505c}th{color:#7ce6cd}</style>'
            '<h1>'+title+'</h1><p>Qwen4-35B-A3B UD-Q3_K_XL · 200 W</p><table>'
            '<tr><th>Moteur</th><th>Scénario</th><th>Mesure ou appels observés</th><th>Résultat</th></tr>'
            + "".join(rows) + '</table></html>')


if __name__ == "__main__":
    if not re.fullmatch("job-[a-f0-9]{16}", sys.argv[1]):
        sys.exit("Specify JOB=job-…")
    folder = Path(os.getenv("POLY_ROOT", DEFAULT))/sys.argv[1]
    (folder/"report.html").write_text(render(folder))
    print(folder/"report.html")
