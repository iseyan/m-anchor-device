#!/usr/bin/env python3
"""Independently audit supplied E10 probability CSVs against configured products.

Uses exact rational arithmetic for configuration weights and CSV decimal values.
Does not import or execute the supplied experiment modules and never writes into
the source bundle. D4u's uniform definition follows supplied e10/run10.py.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
import sys


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decimal_string(value: Fraction) -> str:
    with localcontext() as context:
        context.prec = 80
        return str(Decimal(value.numerator) / Decimal(value.denominator))


def check_choices(choices):
    if not isinstance(choices, list) or not choices:
        raise ValueError("each slot must have a nonempty choices list")
    result = []
    seen = set()
    for pair in choices:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("each choice must be [text, positive weight]")
        word, weight = pair
        if not isinstance(word, str) or not word or word in seen:
            raise ValueError("choice words must be nonempty and unique within a slot")
        if isinstance(weight, bool) or not isinstance(weight, (int, Decimal)):
            raise ValueError("weights must be finite positive numbers")
        weight = Fraction(weight)
        if weight <= 0:
            raise ValueError("weights must be positive")
        seen.add(word)
        result.append((word, weight))
    return result


def expected_product(slots, uniform=False):
    totals = [sum(weight for _, weight in slot) for slot in slots]
    normalised = [
        {word: weight / total for word, weight in slot}
        for slot, total in zip(slots, totals)
    ]
    keys = list(itertools.product(*[[word for word, _ in slot] for slot in slots]))
    expected = {}
    for key in keys:
        probability = Fraction(1, len(keys)) if uniform else Fraction(1)
        if not uniform:
            for word, weights in zip(key, normalised):
                probability *= weights[word]
        expected[key] = probability
    return expected


def audit_csv(path, fields, expected, tolerance, top_count):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != fields + ["probability"]:
            raise ValueError(f"unexpected CSV columns in {path.name}: {reader.fieldnames}")
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"malformed CSV row {line_number} in {path.name}")
            key = tuple(row[field] for field in fields)
            value = Decimal(row["probability"])
            if not value.is_finite() or not 0 <= value <= 1:
                raise ValueError(f"invalid probability at {path.name}:{line_number}")
            rows.append((key, Fraction(value), row["probability"], line_number))
    if not rows:
        raise ValueError(f"empty probability table: {path.name}")

    counts = Counter(key for key, _, _, _ in rows)
    missing = [key for key in expected if key not in counts]
    unknown = [key for key in counts if key not in expected]
    duplicates = [
        {"message": dict(zip(fields, key)), "occurrences": count}
        for key, count in counts.items() if count > 1
    ]
    differences = [
        (abs(value - expected[key]), key, line_number)
        for key, value, _, line_number in rows if key in expected
    ]
    max_error = max((item[0] for item in differences), default=Fraction(0))
    outside = [
        {"message": dict(zip(fields, key)), "line": line_number,
         "absolute_error": decimal_string(error)}
        for error, key, line_number in differences if error > tolerance
    ]
    total = sum((value for _, value, _, _ in rows), Fraction(0))
    observed_max = max(value for _, value, _, _ in rows)
    expected_max = max(expected.values())
    lookup = {key: (value, raw) for key, value, raw, _ in rows}
    # Stable ordering preserves configuration Cartesian order for equal probabilities.
    top_keys = sorted(expected, key=lambda key: -expected[key])[:top_count]
    top = []
    for key in top_keys:
        actual = lookup.get(key)
        top.append({
            "message": dict(zip(fields, key)),
            "expected_fraction": str(expected[key]),
            "expected_probability": float(expected[key]),
            "csv_probability_text": actual[1] if actual else None,
            "absolute_error": decimal_string(abs(actual[0] - expected[key])) if actual else None,
        })
    complete = not missing and not unknown and not duplicates
    sum_error = abs(total - 1)
    return {
        "csv": str(path), "csv_size_bytes": path.stat().st_size, "columns": fields,
        "row_count": len(rows), "unique_message_count": len(counts),
        "expected_message_count": len(expected), "complete": complete,
        "duplicate_messages": duplicates,
        "missing_messages": [dict(zip(fields, key)) for key in missing],
        "unknown_messages": [dict(zip(fields, key)) for key in unknown],
        "csv_sum_exact": decimal_string(total), "csv_sum_float": float(total),
        "expected_sum_exact": str(sum(expected.values(), Fraction(0))),
        "sum_absolute_error": decimal_string(sum_error),
        "csv_pmax": float(observed_max), "csv_pmax_exact_decimal": decimal_string(observed_max),
        "expected_pmax": float(expected_max), "expected_pmax_fraction": str(expected_max),
        "expected_pmax_message_count": sum(p == expected_max for p in expected.values()),
        "compared_row_count": len(differences),
        "exact_rational_match_count": sum(error == 0 for error, _, _ in differences),
        "max_absolute_probability_error": decimal_string(max_error),
        "rows_outside_tolerance": outside,
        "all_probabilities_within_tolerance": not outside and len(differences) == len(rows),
        "top_order": "descending expected probability; configuration order breaks ties",
        "top_probabilities": top,
        "pass": complete and not outside and sum_error <= tolerance,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="unmodified supplied bundle root")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--absolute-tolerance", default="1e-15")
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    out = args.out.resolve()
    if out == root or root in out.parents:
        parser.error("output must be outside the source bundle")
    tolerance = Fraction(Decimal(args.absolute_tolerance))
    if tolerance < 0 or args.top < 1:
        parser.error("tolerance must be nonnegative and top must be positive")
    source_names = ["e6/config.json", "e10/config10.json", "e10/run10.py"] + [
        f"e10/probability_tables/{name}.csv" for name in ("D4", "D4u", "D6")
    ]
    before = {name: sha256(root / name) for name in source_names}
    c6 = json.loads((root / "e6/config.json").read_text(encoding="utf-8-sig"), parse_float=Decimal)
    c10 = json.loads((root / "e10/config10.json").read_text(encoding="utf-8-sig"), parse_float=Decimal)
    base_fields = [slot["name"] for slot in c6["slots"]]
    if len(base_fields) != 4 or len(set(base_fields)) != 4:
        raise ValueError("this audit expects the four declared E6 slots")
    slots = [check_choices(slot["choices"]) for slot in c6["slots"]]
    extra = [check_choices(choices) for choices in c10["extra_slots"]]
    if len(extra) != 2:
        raise ValueError("this audit expects the two declared E10 extra slots")
    definitions = {
        "D4": (base_fields, slots, False),
        "D4u": (base_fields, slots, True),
        "D6": (base_fields + ["amount", "subject"], slots + extra, False),
    }
    distributions = {}
    for name, (fields, choices, uniform) in definitions.items():
        result = audit_csv(root / f"e10/probability_tables/{name}.csv", fields,
                           expected_product(choices, uniform), tolerance, args.top)
        result["definition"] = "uniform over full Cartesian support" if uniform else "product of normalised configured slot weights"
        distributions[name] = result
    after = {name: sha256(root / name) for name in source_names}
    unchanged = before == after
    result = {
        "audit_schema": "e10-probability-audit-1.0",
        "source_root": str(root), "script_sha256": sha256(Path(__file__)),
        "python_version": sys.version.split()[0], "source_sha256": before,
        "source_files_unchanged": unchanged,
        "absolute_tolerance": decimal_string(tolerance),
        "method": "independent exact rational products and exact rational parsing of CSV decimals; no experiment modules imported",
        "definition_source": "e6/config.json and e10/config10.json; D4u uniform flag and extra-slot order from supplied e10/run10.py",
        "extra_slot_column_mapping": {"extra_slots[0]": "amount", "extra_slots[1]": "subject"},
        "distributions": distributions,
        "all_pass": unchanged and all(item["pass"] for item in distributions.values()),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "all_pass": result["all_pass"],
                      "source_files_unchanged": unchanged}, ensure_ascii=False))
    return 0 if result["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
