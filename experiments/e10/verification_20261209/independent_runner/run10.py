#!/usr/bin/env python3
"""Simulate an ideal iid candidate-list game; no cipher, key enumeration, or AI renderer is run."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time

import numpy as np


IMPLEMENTATION_VERSION = "1.0.0"
MODE = "ideal_candidate_list"
Z95 = 1.959963984540054
OUTPUT_NAMES = ("config.json", "per_trial.csv", "summary.csv", "summary.json")
TRIAL_FIELDS = ("bits", "trial_id", "true_message", "guess_message", "max_count",
                "content_correct", "true_position", "guessed_position", "position_correct")
SUMMARY_FIELDS = (
    "key_bits", "candidate_count", "trials", "content_successes", "content_rate",
    "content_wilson95_low", "content_wilson95_high", "conditional_optimum_mean",
    "conditional_optimum_mc_se", "conditional_optimum_mc95_low", "conditional_optimum_mc95_high",
    "position_successes", "position_rate", "position_wilson95_low", "position_wilson95_high",
    "position_theory", "pmax",
)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatedConfig:
    original: dict
    probabilities: np.ndarray
    distribution_info: dict
    seed: int
    trials: int
    key_bits: tuple


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ConfigError("JSON contains a non-finite number")
    return value


def _unique_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError(f"Duplicate JSON member: {key!r}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ConfigError(f"Non-finite JSON constant: {value}")


def _positive_integer(value, name):
    if type(value) is not int or value < 1:
        raise ConfigError(f"{name} must be a positive integer")
    return value


def validate_config(config):
    if not isinstance(config, dict):
        raise ConfigError("Config must be an object")
    for field in ("experiment_id", "model"):
        if not isinstance(config.get(field), str) or not config[field].strip():
            raise ConfigError(f"{field} must be a nonempty string")
    if not isinstance(config.get("provenance"), (dict, str)) or not config["provenance"]:
        raise ConfigError("provenance must be a nonempty object or string")
    seed = config.get("seed")
    if type(seed) is not int or seed < 0:
        raise ConfigError("seed must be a nonnegative integer")
    trials = _positive_integer(config.get("trials"), "trials")
    bits = config.get("key_bits")
    if not isinstance(bits, list) or not bits:
        raise ConfigError("key_bits must be a nonempty list")
    if any(type(bit) is not int or not 0 <= bit <= 62 for bit in bits):
        raise ConfigError("Every key_bits entry must be an integer in 0..62")
    if len(set(bits)) != len(bits):
        raise ConfigError("key_bits must not contain duplicates")
    distribution = config.get("distribution")
    if not isinstance(distribution, dict):
        raise ConfigError("distribution must be an object")
    if not isinstance(distribution.get("id"), str) or not distribution["id"].strip():
        raise ConfigError("distribution.id must be a nonempty string")
    kind = distribution.get("type")
    if kind == "uniform":
        if "probabilities" in distribution:
            raise ConfigError("A uniform distribution must not also provide probabilities")
        size = _positive_integer(distribution.get("size"), "distribution.size")
        probabilities = np.full(size, 1.0 / size, dtype=np.float64)
        input_sum = math.fsum(probabilities)
    elif kind == "explicit":
        values = distribution.get("probabilities")
        if not isinstance(values, list) or not values:
            raise ConfigError("Explicit probabilities must be a nonempty list")
        for value in values:
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ConfigError("Each probability must be a finite, nonnegative number")
        size = len(values)
        if "size" in distribution and (type(distribution["size"]) is not int or distribution["size"] != size):
            raise ConfigError("Explicit distribution.size must match the probability list")
        input_sum = math.fsum(values)
        if not math.isclose(input_sum, 1.0, rel_tol=0.0, abs_tol=1e-12):
            raise ConfigError("Explicit probabilities must sum to 1 (absolute tolerance 1e-12)")
        probabilities = np.asarray(values, dtype=np.float64) / input_sum
    else:
        raise ConfigError("distribution.type must be 'uniform' or 'explicit'")
    labels = distribution.get("labels")
    if labels is not None:
        if not isinstance(labels, list) or len(labels) != size:
            raise ConfigError("labels must be an array with one label per message")
        if any(not isinstance(label, str) or not label for label in labels) or len(set(labels)) != size:
            raise ConfigError("labels must be distinct nonempty strings")
    probabilities.setflags(write=False)
    return ValidatedConfig(
        original=config, probabilities=probabilities, seed=seed, trials=trials, key_bits=tuple(bits),
        distribution_info={"id": distribution["id"], "type": kind, "size": size,
                           "pmax": float(np.max(probabilities)), "input_probability_sum": input_sum,
                           "probability_handling": "Uniform 1/size, or explicit probabilities divided by their near-one sum; no distribution is inferred."},
    )


def load_config(path):
    raw = Path(path).read_bytes()
    try:
        config = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_members,
                            parse_constant=_invalid_constant, parse_float=_finite_float)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Invalid UTF-8 JSON config: {exc}") from exc
    return raw, validate_config(config)


def wilson95(successes, trials):
    """Two-sided 95% Wilson score interval for a binomial success probability."""
    if type(trials) is not int or trials <= 0 or type(successes) is not int or not 0 <= successes <= trials:
        raise ValueError("Require integer 0 <= successes <= trials and trials > 0")
    proportion = successes / trials
    denominator = 1.0 + Z95 * Z95 / trials
    center = (proportion + Z95 * Z95 / (2.0 * trials)) / denominator
    half_width = Z95 * math.sqrt(proportion * (1.0 - proportion) / trials
                                + Z95 * Z95 / (4.0 * trials * trials)) / denominator
    return (0.0 if successes == 0 else max(0.0, center - half_width),
            1.0 if successes == trials else min(1.0, center + half_width))


def batch_size_for(message_count):
    # Counts, cumulative counts, and one Boolean comparison matrix use about 17 bytes/cell.
    return min(512, max(1, (32 * 1024 * 1024) // (17 * message_count)))


def simulate_one(key_bits, probabilities, trials, seed, writer=None):
    """Compute the exact count-game law without materializing or enumerating keys.

    Conditional on counts C, the iid candidate sequence is a uniform permutation
    of that multiset. For uniform J independent of the sequence,
        P(J=j, X_J=m | C) = (1/N) * (C_m/N).
    We therefore sample J and X_J independently given C, using separate streams.
    This integrates out ordering; it does not sort messages into fixed positions.
    """
    candidate_count = 1 << key_bits
    size = len(probabilities)
    rng_counts = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, key_bits, 0])))
    rng_content = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, key_bits, 1])))
    rng_position = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, key_bits, 2])))
    batch_size = batch_size_for(size)
    content_successes = 0
    position_successes = 0
    sum_max = 0
    sum_max_squared = 0
    for offset in range(0, trials, batch_size):
        batch = min(batch_size, trials - offset)
        counts = rng_counts.multinomial(candidate_count, probabilities, size=batch)
        guesses = counts.argmax(axis=1)  # Deterministic tie break: smallest message index.
        maximums = counts[np.arange(batch), guesses]
        cumulative = np.cumsum(counts, axis=1, dtype=np.int64)
        # This uniform draw selects content mass, not the true position in an ordered list.
        mass_draw = rng_content.integers(0, candidate_count, size=batch, dtype=np.int64)
        true_messages = np.sum(cumulative <= mass_draw[:, None], axis=1, dtype=np.int64)
        true_positions = rng_position.integers(0, candidate_count, size=batch, dtype=np.int64)
        content_correct = true_messages == guesses
        position_correct = true_positions == 0
        content_successes += int(content_correct.sum())
        position_successes += int(position_correct.sum())
        maxima = maximums.tolist()
        sum_max += sum(maxima)
        sum_max_squared += sum(value * value for value in maxima)
        if writer is not None:
            writer.writerows(
                (key_bits, offset + index + 1, int(true_messages[index]), int(guesses[index]),
                 maxima[index], int(content_correct[index]), int(true_positions[index]), 0,
                 int(position_correct[index]))
                for index in range(batch)
            )
    conditional_mean = sum_max / (trials * candidate_count)
    if trials > 1:
        # Exact integer numerator avoids cancellation when the conditional optimum is constant.
        numerator = trials * sum_max_squared - sum_max * sum_max
        standard_error = math.sqrt(numerator / (trials * trials * (trials - 1) * candidate_count * candidate_count))
        mc_low = max(0.0, conditional_mean - Z95 * standard_error)
        mc_high = min(1.0, conditional_mean + Z95 * standard_error)
    else:
        standard_error = mc_low = mc_high = None
    content_low, content_high = wilson95(content_successes, trials)
    position_low, position_high = wilson95(position_successes, trials)
    return {
        "key_bits": key_bits, "candidate_count": candidate_count, "trials": trials,
        "content_successes": content_successes, "content_rate": content_successes / trials,
        "content_wilson95_low": content_low, "content_wilson95_high": content_high,
        "conditional_optimum_mean": conditional_mean, "conditional_optimum_mc_se": standard_error,
        "conditional_optimum_mc95_low": mc_low, "conditional_optimum_mc95_high": mc_high,
        "position_successes": position_successes, "position_rate": position_successes / trials,
        "position_wilson95_low": position_low, "position_wilson95_high": position_high,
        "position_theory": 1.0 / candidate_count, "pmax": float(np.max(probabilities)),
    }


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def file_fingerprint(path):
    digest = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return {"sha256": digest.hexdigest(), "bytes": size}


def emit(value):
    print(json.dumps(value, ensure_ascii=True, allow_nan=False), flush=True)


def run_experiment(config_path, out_path):
    raw_config, config = load_config(config_path)
    out = Path(out_path)
    if out.is_symlink():
        raise ConfigError("Output directory must not be a symbolic link")
    if out.exists() and not out.is_dir():
        raise ConfigError("Output path must be a directory")
    collisions = [name for name in OUTPUT_NAMES if (out / name).exists() or (out / name).is_symlink()]
    if collisions:
        raise ConfigError("Output artifacts already exist; use a different --out directory: " + ", ".join(collisions))
    out.mkdir(parents=True, exist_ok=True)
    started_at = utc_now()
    started_monotonic = time.perf_counter()
    source_fingerprint = file_fingerprint(Path(__file__).resolve())
    # Exclusive creation prevents overwriting an existing or concurrently created artifact.
    with (out / "config.json").open("xb") as handle:
        handle.write(raw_config)
    results = []
    with (out / "per_trial.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(TRIAL_FIELDS)
        for bits in config.key_bits:
            result = simulate_one(bits, config.probabilities, config.trials, config.seed, writer=writer)
            results.append(result)
            emit({"event": "key_bits_completed", "mode": MODE, "key_bits": bits,
                  "content_successes": result["content_successes"], "position_successes": result["position_successes"],
                  "trials": config.trials})
    with (out / "summary.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    metadata = {
        "schema_version": "1.0", "implementation_version": IMPLEMENTATION_VERSION,
        "status": "completed", "mode": MODE,
        "experiment_id": config.original["experiment_id"], "model_label": config.original["model"],
        "provenance": config.original["provenance"],
        "scope": "New ideal candidate-list simulation; not a rerun of the original E10 implementation.",
        "implemented": {"iid_candidate_count_game": True, "encryption_or_decryption": False,
                        "key_enumeration": False, "quantum_computation": False},
        "q3_renderer_comparison": {"status": "not_implemented_not_run",
                                   "reason": "This implementation does not load or evaluate RT/RA/RM/RX rendering tables."},
        "started_at_utc": started_at, "finished_at_utc": utc_now(),
        "elapsed_seconds": time.perf_counter() - started_monotonic,
        "environment": {"python": sys.version, "python_implementation": platform.python_implementation(),
                        "numpy": np.__version__, "platform": platform.platform(), "byteorder": sys.byteorder},
        "source_code": {"file": "run10.py", **source_fingerprint},
        "config": {"stored_file": "config.json", "sha256": hashlib.sha256(raw_config).hexdigest(),
                   "bytes": len(raw_config)},
        "randomness": {"seed": config.seed, "generator": "PCG64", "seed_sequence": "[seed, key_bits, purpose]",
                       "purposes": {"0": "multinomial counts", "1": "true content by count mass", "2": "true position"},
                       "batch_size": batch_size_for(len(config.probabilities))},
        "distribution": config.distribution_info,
        "game": {
            "candidate_count": "N = 2**key_bits",
            "candidates": "N iid messages from the configured P; counts have Multinomial(N, P) law.",
            "candidate_order": "Uniform random permutation conditional on counts, integrated out; no ordered candidate list is stored.",
            "true_position": "Uniform on 0..N-1, independent of candidate sequence.",
            "true_content": "Sampled by counts/N independently of true_position conditional on counts, exactly integrating out candidate ordering.",
            "attacker_observation": "Candidate contents only; their counts suffice for the optimal content guess.",
            "content_guess": "Message with highest count; ties choose the lowest message index.",
            "position_guess": "Fixed position 0; success probability is 1/N.",
            "message_encoding": "Zero-based index; any labels remain in the copied config.",
        },
        "statistics": {
            "units": "All rates and interval endpoints are proportions in [0, 1], not percentages.",
            "observed_intervals": "Two-sided 95% Wilson score intervals; zero observed successes retain a positive upper endpoint.",
            "conditional_optimum": "Monte Carlo average of max_count/N; an estimate of optimal expected content success in this declared model.",
            "conditional_mc_interval": "Mean +/- 1.959963984540054 * sample standard error, clipped to [0,1]; normal approximation for Monte Carlo sampling error, not a cryptographic security guarantee.",
            "single_trial": "For n=1, the conditional Monte Carlo SE and interval are null.",
        },
        "expected_reported_results": {"provided": "expected_reported_results" in config.original,
                                      "used_for_simulation": False,
                                      "value": config.original.get("expected_reported_results")},
        "output_artifacts": {name: file_fingerprint(out / name) for name in OUTPUT_NAMES if name != "summary.json"},
        "results": results,
    }
    # summary.json is written last: absent summary means the run was not completed.
    with (out / "summary.json").open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(metadata, handle, ensure_ascii=True, indent=2, allow_nan=False)
        handle.write("\n")
    emit({"event": "run_completed", "mode": MODE, "out": str(out.absolute()),
          "summary": str((out / "summary.json").absolute()), "trial_rows": config.trials * len(config.key_bits),
          "q3_renderer_comparison": "not_implemented_not_run"})
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=IMPLEMENTATION_VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check-config", help="Validate the declared inputs without running trials")
    check.add_argument("--config", required=True)
    run = commands.add_parser("run", help="Run the ideal candidate-list simulation in a new output directory")
    run.add_argument("--config", required=True)
    run.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "check-config":
            raw, config = load_config(args.config)
            emit({"valid": True, "mode": MODE, "experiment_id": config.original["experiment_id"],
                  "trials_per_key_bits": config.trials, "key_bits": list(config.key_bits),
                  "distribution": config.distribution_info, "config_sha256": hashlib.sha256(raw).hexdigest(),
                  "expected_reported_results_used_for_simulation": False,
                  "q3_renderer_comparison": "not_implemented_not_run"})
        else:
            run_experiment(args.config, args.out)
        return 0
    except (ConfigError, OSError, ValueError, OverflowError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
