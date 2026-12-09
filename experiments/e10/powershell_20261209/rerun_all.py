"""Reproduce the supplied E10 and rerun the independent experiments and audits."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--plots", action="store_true", help="Also generate the figure and analysis report")
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists():
        raise SystemExit("Use a new --out directory; existing results are preserved.")
    bundle = HERE / "received" / "manchor_e10_bundle"
    runner = HERE / "independent_runner" / "run10.py"
    required = [bundle / "MANIFEST.json", runner, HERE / "validate_trials.py"]
    if any(not path.is_file() for path in required):
        raise SystemExit("Incomplete kit: extract the entire ZIP before running.")
    out.mkdir(parents=True)
    started = time.perf_counter()
    calls = []
    commands = [
        [HERE / "reproduce_original.py", "--bundle", bundle, "--out", out / "original_reproduction"],
        [HERE / "prepare_configs.py", "--bundle", bundle, "--out", out / "configs"],
    ]
    for name in ("D4", "D4u", "D6"):
        commands.append([runner, "run", "--config", out / "configs" / (name + ".json"),
                         "--out", out / "independent" / name])
    commands += [
        [HERE / "table_audit" / "probability_audit.py", "--root", bundle,
         "--out", out / "table_audit" / "probability_audit.json"],
        [HERE / "table_audit" / "renderer_audit.py", "--bundle-root", bundle,
         "--out", out / "table_audit" / "renderer_audit.json"],
        [HERE / "validate_trials.py", "--root", out, "--source", runner,
         "--out", out / "trial_validation.json"],
    ]
    for command in commands:
        call = [sys.executable, "-B", "-u"] + list(map(str, command))
        print("RUN", Path(command[0]).name, flush=True)
        before = time.perf_counter()
        subprocess.run(call, check=True)
        calls.append({"script": Path(command[0]).name,
                      "elapsed_seconds": time.perf_counter() - before, "exit_code": 0})
    full = json.loads((out / "table_audit" / "renderer_audit.json").read_text(encoding="utf-8"))
    brief = {key: value for key, value in full.items() if key != "tables"}
    brief["tables"] = {name: {key: value for key, value in data.items() if key != "row_checks"}
                       for name, data in full["tables"].items()}
    brief["full_row_audit_file"] = "renderer_audit.json"
    (out / "table_audit" / "renderer_summary.json").write_text(
        json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.plots:
        subprocess.run([sys.executable, "-B", str(HERE / "build_report.py"), "--root", str(out)], check=True)
    receipt = {"completed": True, "elapsed_seconds": time.perf_counter() - started,
               "steps": calls, "plots_requested": args.plots}
    (out / "rerun_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
