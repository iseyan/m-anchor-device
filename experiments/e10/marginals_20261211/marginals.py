"""Aggregate E10's published prior over the original fields and action.

Usage: python marginals.py PATH_TO_E10_Verification_20261209.zip
No new samples are drawn. Only Python's standard library is used.
"""
import argparse
import csv
from collections import defaultdict
from fractions import Fraction
import hashlib
from io import StringIO
import json
from math import fsum
from pathlib import Path
from zipfile import ZipFile

FILES = {
    "D4": ("adfb743f2e8f8614e3f88c0510c643aa0e17202cc54fb5a5316cdb1615f8c401", 625),
    "D4u": ("0946752388eca3f1f239d695cff3fa767995601a4ea944eef5117b652fbacdb6", 625),
    "D6": ("644d50d118c72c7964b30b04e9171e558fbc916563ce57578bcb3be2a9fb58da", 15625),
}
FOUR = ("who", "when", "where", "action")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    args = parser.parse_args()
    result = {"method": "Group CSV probabilities by target; sum, then take the largest group. No observations or candidate list used. Fractions are small-denominator reconstructions of CSV decimals.", "distributions": {}}
    projections = {}
    with ZipFile(args.zip) as z:
        for name, (expected, n) in FILES.items():
            suffix = f"/e10/probability_tables/{name}.csv"
            files = [p for p in z.namelist() if p.endswith(suffix)]
            if len(files) != 1:
                raise ValueError(f"{name}: expected one source, got {files}")
            raw = z.read(files[0])
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(f"{name}: unexpected CSV hash")
            rows = list(csv.DictReader(StringIO(raw.decode("utf-8-sig"))))
            if len(rows) != n or abs(fsum(float(r["probability"]) for r in rows) - 1) > 1e-12:
                raise ValueError(f"{name}: size or total probability mismatch")
            out = {"source_sha256": expected, "rows": n}
            targets = {"complete": tuple(k for k in rows[0] if k != "probability"), "original_four": FOUR, "action_only": ("action",)}
            for target, cols in targets.items():
                groups = defaultdict(list)
                for r in rows:
                    groups[tuple(r[c] for c in cols)].append(float(r["probability"]))
                sums = {key: fsum(p) for key, p in groups.items()}
                maximum = max(sums.values())
                fraction = Fraction(maximum).limit_denominator(1000000)
                if abs(float(fraction) - maximum) > 1e-12:
                    raise ValueError(f"{name}: fraction reconstruction failed")
                out[target] = {"groups": len(sums), "max_prior_fraction": str(fraction),
                               "max_prior_percent": round(100 * maximum, 10),
                               "num_tied_modes": sum(abs(v - maximum) < 1e-14 for v in sums.values())}
                if target == "action_only":
                    out[target]["top_actions"] = sorted(k[0] for k, v in sums.items() if abs(v - maximum) < 1e-14)
                if target == "original_four":
                    projections[name] = sums
            result["distributions"][name] = out
    if projections["D4"].keys() != projections["D6"].keys():
        raise ValueError("Unequal supports")
    gap = max(abs(a - projections["D6"][key]) for key, a in projections["D4"].items())
    result["D4_vs_projected_D6"] = {"groups_checked": len(projections["D4"]), "max_abs_difference": gap, "match_within_1e-12": gap <= 1e-12}
    print(json.dumps(result, ensure_ascii=True, indent=2))

if __name__ == "__main__":
    main()
