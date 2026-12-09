#!/usr/bin/env python3
"""Recheck saved independent E10 trials without rerunning an experiment.

Usage:
  python validate_trials.py --root ROOT --out NEW_JSON
  python validate_trials.py --root ROOT --out NEW_JSON --previous-uniform OLD_RUN
  python validate_trials.py --root ROOT --out NEW_JSON --source RUNNER_PY

OLD_RUN may be a run directory or per_trial.csv[.gz]. Inputs are read-only;
the output JSON must not already exist. A failure report also returns nonzero.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
from itertools import zip_longest
import json
import math
from pathlib import Path
import sys


Z95 = 1.959963984540054
DISTRIBUTIONS = ("D4", "D4u", "D6")
PREVIOUS_BITS = frozenset((0, 2, 4, 6, 8, 10, 12, 16))
FIELDS = ("bits", "trial_id", "true_message", "guess_message", "max_count",
          "content_correct", "true_position", "guessed_position", "position_correct")
MAX_ERROR_DETAILS = 30


class Checks:
    def __init__(self):
        self.count = 0
        self.details = []

    def require(self, condition, message):
        if not condition:
            self.count += 1
            if len(self.details) < MAX_ERROR_DETAILS:
                self.details.append(message)
        return bool(condition)

    def result(self):
        return {"passed": self.count == 0, "error_count": self.count,
                "error_details": self.details, "error_details_truncated": self.count > len(self.details)}


def load_json(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def binary_stream(path):
    path = Path(path)
    return gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")


def text_stream(path):
    path = Path(path)
    return gzip.open(path, "rt", encoding="utf-8", newline="") if path.suffix == ".gz" else path.open(encoding="utf-8", newline="")


def fingerprint(path, decompress=False):
    digest = hashlib.sha256()
    size = 0
    opener = binary_stream if decompress else lambda p: Path(p).open("rb")
    with opener(path) as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            digest.update(block)
    return {"sha256": digest.hexdigest(), "bytes": size}


def choose_csv(directory):
    directory = Path(directory)
    for name in ("per_trial.csv", "per_trial.csv.gz"):
        path = directory / name
        if path.is_file():
            return path
    raise FileNotFoundError(f"No per_trial.csv or per_trial.csv.gz in {directory}")


def same_decoded_bytes(first, second):
    with binary_stream(first) as left, binary_stream(second) as right:
        while True:
            a, b = left.read(1024 * 1024), right.read(1024 * 1024)
            if a != b:
                return False
            if not a:
                return True


def check_fingerprint(actual, expected, label, checks):
    if not checks.require(isinstance(expected, dict), f"Missing fingerprint: {label}"):
        return False
    return checks.require(actual == {"sha256": expected.get("sha256"), "bytes": expected.get("bytes")},
                          f"Fingerprint mismatch: {label}")


def resolve_source(root, expected, checks, source_path=None):
    if not checks.require(isinstance(expected, dict), "Missing summary.source_code fingerprint"):
        return {"matched": False}
    filename = expected.get("file")
    if not checks.require(isinstance(filename, str) and Path(filename).name == filename,
                          "source_code.file must be a basename"):
        return {"matched": False}
    # An explicit source is checked exclusively. The parent-directory fallback
    # supports a rerun ROOT alongside the kit's independent_runner directory.
    candidates = (source_path,) if source_path is not None else (
        root / filename, root / "independent_runner" / filename,
        root.parent / "independent_runner" / filename,
        root / "implementation" / filename, root / "independent" / filename)
    inspected = []
    seen = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        actual = fingerprint(path)
        inspected.append({"path": str(resolved), **actual})
        if actual == {"sha256": expected.get("sha256"), "bytes": expected.get("bytes")}:
            return {"matched": True, "path": str(resolved), **actual}
    checks.require(False, "No available runner source matches summary.source_code")
    return {"matched": False, "inspected": inspected, "candidate_paths": [str(p) for p in candidates]}


def probability_info(config):
    dist = config["distribution"]
    if dist["type"] == "uniform":
        size = dist["size"]
        if type(size) is not int or size < 1:
            raise ValueError("Invalid uniform alphabet size")
        return size, size, 1.0 / size, None
    if dist["type"] != "explicit":
        raise ValueError("Unsupported probability distribution")
    probabilities = dist["probabilities"]
    if not isinstance(probabilities, list) or not probabilities:
        raise ValueError("Missing explicit probabilities")
    if any(type(p) not in (int, float) or not math.isfinite(p) or p < 0 for p in probabilities):
        raise ValueError("Invalid explicit probabilities")
    total = math.fsum(probabilities)
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("Probabilities do not sum to one")
    return len(probabilities), sum(p > 0 for p in probabilities), max(probabilities) / total, probabilities


def wilson(successes, n):
    p = successes / n
    z2 = Z95 * Z95
    denominator = 1.0 + z2 / n
    center = (p + z2 / (2 * n)) / denominator
    half = Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    return (0.0 if successes == 0 else max(0.0, center - half),
            1.0 if successes == n else min(1.0, center + half))


def compare_number(actual, expected, name, checks):
    if expected is None:
        checks.require(actual is None, f"{name}: expected null")
    else:
        valid = type(actual) in (int, float) and math.isfinite(actual)
        checks.require(valid and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-15),
                       f"{name}: summary={actual!r}, recalculated={expected!r}")


def recompute_trials(csv_path, config, summary, checks):
    bits_list = config["key_bits"]
    planned_n = config["trials"]
    if not isinstance(bits_list, list) or not bits_list or any(type(k) is not int or not 0 <= k <= 62 for k in bits_list):
        raise ValueError("Invalid config key_bits")
    if len(bits_list) != len(set(bits_list)) or type(planned_n) is not int or planned_n < 1:
        raise ValueError("Invalid config trial plan")
    size, support, pmax, probabilities = probability_info(config)
    raw_results = summary["results"]
    if not isinstance(raw_results, list):
        raise ValueError("Invalid summary results")
    by_bits = {row["key_bits"]: row for row in raw_results}
    checks.require(len(by_bits) == len(raw_results), "Duplicate key_bits in summary")
    checks.require([row["key_bits"] for row in raw_results] == bits_list, "Summary key_bits/order do not match config")
    checks.require(summary.get("mode") == "ideal_candidate_list", "Unexpected run mode")
    checks.require(summary.get("status") == "completed", "Run summary is not completed")
    checks.require(summary.get("randomness", {}).get("seed") == config["seed"], "Config/summary seed mismatch")
    checks.require(summary.get("experiment_id") == config.get("experiment_id"), "Config/summary experiment_id mismatch")
    checks.require(summary.get("distribution", {}).get("size") == size, "Config/summary alphabet size mismatch")
    compare_number(summary.get("distribution", {}).get("pmax"), pmax, "distribution.pmax", checks)
    aggregates = {k: {"n": 0, "content": 0, "position": 0, "summax": 0, "summax_squared": 0} for k in bits_list}
    total_rows = 0
    initial_errors = checks.count
    with text_stream(csv_path) as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if not checks.require(header == list(FIELDS), "Unexpected per_trial CSV header/order"):
            return {"trial_rows": 0, "all_rows_valid": False, "summary_recomputed_from_trials": False}
        for row in reader:
            total_rows += 1
            row_errors = checks.count
            label = f"CSV row {total_rows + 1}"
            if not checks.require(len(row) == len(FIELDS), f"{label}: incorrect column count"):
                continue
            try:
                bits, trial_id, true_message, guess_message, maximum, content_ok, true_position, guess_position, position_ok = map(int, row)
            except ValueError:
                checks.require(False, f"{label}: noninteger field")
                continue
            if not checks.require(bits in aggregates, f"{label}: unexpected key_bits {bits}"):
                continue
            candidate_count = 1 << bits
            block = (total_rows - 1) // planned_n
            checks.require(block < len(bits_list) and bits_list[block] == bits,
                           f"{label}: key-bit block/order mismatch")
            checks.require(trial_id == (total_rows - 1) % planned_n + 1,
                           f"{label}: missing, duplicated, or out-of-order trial_id")
            checks.require(0 <= true_message < size and 0 <= guess_message < size,
                           f"{label}: message index out of range")
            checks.require(0 <= true_position < candidate_count and 0 <= guess_position < candidate_count,
                           f"{label}: position out of range")
            checks.require(guess_position == 0, f"{label}: position guess is not the declared fixed zero")
            checks.require((candidate_count + support - 1) // support <= maximum <= candidate_count,
                           f"{label}: max_count outside possible bounds")
            checks.require(content_ok in (0, 1) and content_ok == int(true_message == guess_message),
                           f"{label}: content_correct inconsistent with message IDs")
            checks.require(position_ok in (0, 1) and position_ok == int(true_position == guess_position),
                           f"{label}: position_correct inconsistent with positions")
            if probabilities is not None and 0 <= true_message < size and 0 <= guess_message < size:
                checks.require(probabilities[true_message] > 0 and probabilities[guess_message] > 0,
                               f"{label}: impossible zero-probability message")
            if checks.count != row_errors:
                continue
            acc = aggregates[bits]
            acc["n"] += 1
            acc["content"] += content_ok
            acc["position"] += position_ok
            acc["summax"] += maximum
            acc["summax_squared"] += maximum * maximum
    checks.require(total_rows == len(bits_list) * planned_n, "CSV total trial count does not match config")
    row_errors = checks.count - initial_errors
    before_summary_checks = checks.count
    recalculated = []
    for bits in bits_list:
        acc = aggregates[bits]
        n = acc["n"]
        expected = by_bits.get(bits)
        checks.require(n == planned_n, f"k={bits}: valid-row count does not match config")
        if n == 0 or not isinstance(expected, dict):
            checks.require(False, f"k={bits}: cannot reconstruct this summary")
            continue
        count = 1 << bits
        mean = acc["summax"] / (n * count)
        if n > 1:
            numerator = n * acc["summax_squared"] - acc["summax"] ** 2
            se = math.sqrt(numerator / (n * n * (n - 1) * count * count))
            lower, upper = max(0.0, mean - Z95 * se), min(1.0, mean + Z95 * se)
        else:
            se = lower = upper = None
        clow, chigh = wilson(acc["content"], n)
        plow, phigh = wilson(acc["position"], n)
        numbers = {
            "content_rate": acc["content"] / n, "position_rate": acc["position"] / n,
            "content_wilson95_low": clow, "content_wilson95_high": chigh,
            "position_wilson95_low": plow, "position_wilson95_high": phigh,
            "conditional_optimum_mean": mean, "conditional_optimum_mc_se": se,
            "conditional_optimum_mc95_low": lower, "conditional_optimum_mc95_high": upper,
            "position_theory": 1.0 / count, "pmax": pmax,
        }
        for key, value in numbers.items():
            compare_number(expected.get(key), value, f"k={bits}.{key}", checks)
        for key, value in (("trials", n), ("candidate_count", count), ("content_successes", acc["content"]),
                           ("position_successes", acc["position"])):
            checks.require(type(expected.get(key)) is int and expected[key] == value,
                           f"k={bits}.{key}: integer count mismatch")
        recalculated.append({"key_bits": bits, "candidate_count": count, **acc, **numbers})
    return {"trial_rows": total_rows, "all_rows_valid": row_errors == 0,
            "summary_recomputed_from_trials": checks.count == before_summary_checks and row_errors == 0,
            "recalculated": recalculated}


def validate_distribution(root, name, source_path=None):
    checks = Checks()
    report = {"distribution": name}
    try:
        directory = root / "independent" / name
        summary_path = directory / "summary.json"
        summary = load_json(summary_path)
        config_path = directory / "config.json"
        config = load_json(config_path)
        checks.require(summary.get("distribution", {}).get("id") == name,
                       "Directory name and distribution ID differ")
        artifacts = summary.get("output_artifacts", {})
        config_hash = fingerprint(config_path)
        check_fingerprint(config_hash, summary.get("config"), "config.json in summary.config", checks)
        check_fingerprint(config_hash, artifacts.get("config.json"), "config.json in output_artifacts", checks)
        report["config_fingerprint"] = config_hash
        report["source"] = resolve_source(root, summary.get("source_code", {}), checks, source_path)
        csv_path = choose_csv(directory)
        csv_hash = fingerprint(csv_path, decompress=True)
        check_fingerprint(csv_hash, artifacts.get("per_trial.csv"), "per_trial.csv decoded bytes", checks)
        report.update({"csv_path": str(csv_path), "csv_fingerprint": csv_hash})
        summary_csv_hash = fingerprint(directory / "summary.csv")
        check_fingerprint(summary_csv_hash, artifacts.get("summary.csv"), "summary.csv", checks)
        report["summary_csv_fingerprint"] = summary_csv_hash
        gz = directory / "per_trial.csv.gz"
        if gz.is_file():
            report["gzip_fingerprint"] = fingerprint(gz)
            report["gzip_decoded_fingerprint"] = fingerprint(gz, decompress=True)
            check_fingerprint(report["gzip_decoded_fingerprint"], artifacts.get("per_trial.csv"),
                              "gzip decoded per_trial.csv", checks)
            if csv_path != gz:
                identical = same_decoded_bytes(csv_path, gz)
                checks.require(identical, "gzip does not decompress to identical CSV bytes")
                report["gzip_decompresses_to_identical_csv"] = identical
            else:
                report["gzip_only_input"] = True
        report.update(recompute_trials(csv_path, config, summary, checks))
        report["summary_json_fingerprint"] = fingerprint(summary_path)
    except (OSError, ValueError, KeyError, TypeError, csv.Error, OverflowError) as exc:
        checks.require(False, f"Validation could not complete: {type(exc).__name__}: {exc}")
    report.update(checks.result())
    return report


def compare_previous_uniform(root, previous):
    checks = Checks()
    report = {"key_bits": sorted(PREVIOUS_BITS)}
    try:
        current = choose_csv(root / "independent" / "D4u")
        previous = choose_csv(previous) if previous.is_dir() else previous
        if not previous.is_file():
            raise FileNotFoundError(previous)
        current_hash, previous_hash = hashlib.sha256(), hashlib.sha256()
        current_bytes = previous_bytes = current_lines = previous_lines = 0
        first_difference = None

        def selected_lines(stream):
            first = next(stream, None)
            if first is not None:
                yield first
            for raw in stream:
                if int(raw.split(b",", 1)[0]) in PREVIOUS_BITS:
                    yield raw

        with binary_stream(current) as new, binary_stream(previous) as old:
            for index, (left, right) in enumerate(zip_longest(selected_lines(new), old), start=1):
                if left is not None:
                    current_hash.update(left)
                    current_bytes += len(left)
                    current_lines += 1
                if right is not None:
                    previous_hash.update(right)
                    previous_bytes += len(right)
                    previous_lines += 1
                if left != right and first_difference is None:
                    first_difference = index
        identical = first_difference is None
        checks.require(identical, "Filtered D4u CSV is not byte-identical to the previous uniform CSV")
        report.update({"current_csv": str(current), "previous_csv": str(previous),
                       "trial_rows": max(0, current_lines - 1), "previous_trial_rows": max(0, previous_lines - 1),
                       "trial_csv_byte_identical_after_filtering_to_previous_key_bits": identical,
                       "first_different_line": first_difference,
                       "filtered_sha256": current_hash.hexdigest(), "filtered_bytes": current_bytes,
                       "previous_decoded_sha256": previous_hash.hexdigest(), "previous_decoded_bytes": previous_bytes})
    except (OSError, ValueError, TypeError) as exc:
        checks.require(False, f"Previous comparison could not complete: {type(exc).__name__}: {exc}")
    report.update(checks.result())
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Review kit containing independent/D4, D4u, and D6")
    parser.add_argument("--out", type=Path, required=True, help="New validation JSON; never overwritten")
    parser.add_argument("--previous-uniform", type=Path, help="Old uniform run directory or per_trial.csv[.gz]")
    parser.add_argument("--source", type=Path,
                        help="Runner source to hash; when supplied, no alternative source is accepted")
    args = parser.parse_args(argv)
    if args.out.exists() or args.out.is_symlink():
        parser.error("--out already exists; choose a new JSON filename")
    root = args.root.resolve()
    if not root.is_dir():
        parser.error("--root must be an existing directory")
    report = {"schema_version": "1.0", "validation_scope": "Saved artifact integrity and trial reaggregation; no experiment was rerun.",
              "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
              "root": str(root), "validator": {"file": "validate_trials.py", **fingerprint(Path(__file__))},
              "source_selection": {"mode": "explicit" if args.source is not None else "relative_discovery",
                                   "requested_path": str(args.source.resolve()) if args.source is not None else None},
              "numeric_tolerance": {"relative": 1e-12, "absolute": 1e-15}, "new_independent_runs": {}}
    for name in DISTRIBUTIONS:
        result = validate_distribution(root, name, args.source)
        report["new_independent_runs"][name] = result
        print(json.dumps({"distribution": name, "passed": result["passed"],
                          "trial_rows": result.get("trial_rows"), "error_count": result["error_count"]}), flush=True)
    if args.previous_uniform is not None:
        report["previous_uniform_overlap"] = compare_previous_uniform(root, args.previous_uniform)
    report["all_checks_pass"] = all(r["passed"] for r in report["new_independent_runs"].values())
    if "previous_uniform_overlap" in report:
        report["all_checks_pass"] &= report["previous_uniform_overlap"]["passed"]
    report["total_trial_rows"] = sum(r.get("trial_rows", 0) for r in report["new_independent_runs"].values())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({"all_checks_pass": report["all_checks_pass"], "total_trial_rows": report["total_trial_rows"],
                      "out": str(args.out.absolute())}), flush=True)
    return 0 if report["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
