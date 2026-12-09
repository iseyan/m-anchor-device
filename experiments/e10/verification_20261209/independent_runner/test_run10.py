"""Small tests of model invariants, interval behavior, and artifact safety."""

import contextlib
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

import run10


def example_config():
    return {"experiment_id": "unit-fixture", "provenance": "synthetic test fixture",
            "model": "ideal_candidate_list", "seed": 12345, "trials": 100,
            "key_bits": [0, 2], "distribution": {"id": "uniform2", "type": "uniform", "size": 2}}


class ModelTests(unittest.TestCase):
    def test_one_candidate_always_identifies_content_and_position(self):
        result = run10.simulate_one(0, np.array([0.2, 0.3, 0.5]), 1000, 7654)
        self.assertEqual(result["content_successes"], 1000)
        self.assertEqual(result["position_successes"], 1000)
        self.assertEqual(result["conditional_optimum_mean"], 1.0)
        self.assertEqual(result["conditional_optimum_mc_se"], 0.0)

    def test_single_message_always_identifies_content(self):
        result = run10.simulate_one(8, np.array([1.0]), 1000, 7654)
        self.assertEqual(result["content_successes"], 1000)
        self.assertEqual(result["conditional_optimum_mean"], 1.0)
        self.assertEqual(result["pmax"], 1.0)
        self.assertEqual(result["position_theory"], 1.0 / 256)

    def test_binary_two_candidate_optimum_matches_exact_enumeration(self):
        # Ordered lists 00, 01, 10, 11 have optimums 1, 1/2, 1/2, 1.
        exact = (1.0 + 0.5 + 0.5 + 1.0) / 4.0
        result = run10.simulate_one(1, np.array([0.5, 0.5]), 50000, 20261209)
        self.assertAlmostEqual(exact, 0.75)
        self.assertLess(abs(result["conditional_optimum_mean"] - exact), 0.005)
        self.assertLess(abs(result["content_rate"] - exact), 0.01)
        self.assertLess(abs(result["position_rate"] - 0.5), 0.01)

    def test_zero_success_wilson_upper_is_positive(self):
        low, high = run10.wilson95(0, 20000)
        self.assertEqual(low, 0.0)
        self.assertGreater(high, 0.0)
        self.assertLess(high, 1.0)

    def test_invalid_configs_are_rejected(self):
        base = example_config()
        invalid = []
        for field, value in (("seed", -1), ("seed", True), ("trials", 0), ("trials", 2.5),
                             ("key_bits", [1, 1]), ("key_bits", [-1]), ("key_bits", [63])):
            config = copy.deepcopy(base)
            config[field] = value
            invalid.append(config)
        for probabilities in ([0.2, 0.2], [-0.1, 1.1], [float("nan"), 1.0], [True, 0.0]):
            config = copy.deepcopy(base)
            config["distribution"] = {"id": "invalid", "type": "explicit", "probabilities": probabilities}
            invalid.append(config)
        for config in invalid:
            with self.subTest(config=config), self.assertRaises(run10.ConfigError):
                run10.validate_config(config)
        explicit = copy.deepcopy(base)
        explicit["distribution"] = {"id": "point", "type": "explicit", "probabilities": [1.0]}
        self.assertEqual(run10.validate_config(explicit).distribution_info["pmax"], 1.0)

    def test_artifacts_and_no_overwrite(self):
        with tempfile.TemporaryDirectory(prefix="run10-test-") as temporary:
            root = Path(temporary)
            config_path = root / "input.json"
            raw = (json.dumps(example_config(), indent=2) + "\n").encode("utf-8")
            config_path.write_bytes(raw)
            out = root / "result"
            with contextlib.redirect_stdout(io.StringIO()):
                summary = run10.run_experiment(config_path, out)
            self.assertEqual((out / "config.json").read_bytes(), raw)
            self.assertEqual(summary["config"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(summary["mode"], "ideal_candidate_list")
            self.assertEqual(summary["q3_renderer_comparison"]["status"], "not_implemented_not_run")
            self.assertEqual(len(summary["source_code"]["sha256"]), 64)
            with (out / "per_trial.csv").open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 200)
            self.assertTrue(all(row["guessed_position"] == "0" for row in rows))
            self.assertTrue(all(0 <= int(row["true_position"]) < 2 ** int(row["bits"]) for row in rows))
            for result in summary["results"]:
                matching = [row for row in rows if int(row["bits"]) == result["key_bits"]]
                self.assertEqual(sum(int(row["content_correct"]) for row in matching), result["content_successes"])
                self.assertEqual(sum(int(row["position_correct"]) for row in matching), result["position_successes"])
            previous = (out / "summary.json").read_bytes()
            with self.assertRaises(run10.ConfigError):
                run10.run_experiment(config_path, out)
            self.assertEqual((out / "summary.json").read_bytes(), previous)


if __name__ == "__main__":
    unittest.main()
