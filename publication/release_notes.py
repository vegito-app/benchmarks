"""Generate Markdown from a published campaign. Run outside the GPU runner."""
import argparse
import json
import math
import re
import subprocess
from urllib.request import urlopen

SITE = "https://images.vegito.app/vegito-app/benchmarks/"
REPO = "vegito-app/benchmarks"


def notes(number, data):
    job = f"job-{number:016x}"
    lines = [
        f"**[Voir la campagne, les vidéos OBS et les relevés GPU]({SITE}index.html#{job})**",
        "",
        f"[Exécution GitHub Actions](https://github.com/{REPO}/actions/runs/{number}) · "
        f"[Données JSON]({SITE}campaign-{job}.json)",
        "",
        "RTX 2080 Ti · limite de 200 W · contexte de 65 536 tokens",
        "",
        "| Moteur | Quantification | Référence | Réservation | Répétition | Hermes |",
        "|---|---|---:|---:|---:|---:|",
    ]
    if len(data["configs"]) != 4:
        raise ValueError("Incomplete campaign")
    for i, row in enumerate(data["configs"]):
        engine = ("PolyStrata", "llama.cpp CUDA")[i % 2]
        quant = ("UD-Q3_K_XL", "UD-Q4_K_M")[i // 2]
        if (row["engine"], row["quant"]) != (engine, quant) or len(row["takes"]) != 3:
            raise ValueError("Unexpected configuration")
        cells = [engine, f"`{quant}`"]
        for take, expected in zip(row["takes"], (5, 23, 23)):
            rate = take["observed_rate"]
            checks = take["checks"]
            if len(checks) != expected or not math.isfinite(rate) or rate < 0:
                raise ValueError("Invalid measures")
            passed = sum(ok is True for ok in checks.values())
            cells.append(f"{rate:.1f} tok/s · {passed}/{expected}".replace(".", ","))
        cases = row["registry"] + row["agent"]
        if len(cases) != 6:
            raise ValueError("Incomplete Hermes report")
        unavailable = row.get("agent_unavailable") or row.get("registry_unavailable")
        cells.append("Hors classement (erreur de requête)" if unavailable else f"{sum(c['passed'] is True for c in cases)}/6")
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "Chaque cellule HTTP indique le débit après le premier fragment et le nombre de contrôles réussis. "
              "La répétition reprend le même prompt. Hermes regroupe trois scénarios dans chacun des deux modes, registre et agent."]
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    job = f"job-{args.run:016x}"
    with urlopen(f"{SITE}campaign-{job}.json", timeout=30) as reply:
        body = notes(args.run, json.load(reply))
    print(body)
    if args.release:
        run = json.loads(subprocess.check_output(["gh","api",f"repos/{REPO}/actions/runs/{args.run}"]))
        if (run["conclusion"] != "success" or run["display_title"] != "Nestor / campaign"
                or run["path"] != ".github/workflows/bench.yml"
                or run["head_repository"]["full_name"] != REPO
                or not re.fullmatch("[a-f0-9]{40}",run["head_sha"])):
            raise ValueError("Unexpected source")
        subprocess.run(["gh","release","create",f"campaign-{args.run}","--repo",REPO,
                        "--target",run["head_sha"],"--latest=false","--title",
                        f"Campagne {args.run} · PolyStrata et llama.cpp CUDA","--notes-file","-"],
                       text=True, input=body, check=True)


if __name__ == "__main__":
    main()
