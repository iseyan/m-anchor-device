"""Post-hoc breakdown of the original uniform E11 pilot, k=8, r=8."""
import json
import math
import platform

import numpy as np

from run11 import posterior, simulate

TRIALS, BITS, REPEATS, TYPES = 2000, 8, 8, 625
SEED = [20261211, 1, BITS]  # index 1 is D4u in run11.py
P = np.full(TYPES, 1 / TYPES)


def replay():
    """Preserve the original draw order, batch size and floating-point decision."""
    rng = np.random.default_rng(np.random.SeedSequence(SEED))
    for start in range(0, TRIALS, 64):
        size = min(64, TRIALS - start)
        true = rng.choice(TYPES, size=size, p=P)
        logw = np.broadcast_to(np.log(P), (size, TYPES)).copy()
        tables = []
        for _ in range(REPEATS):
            counts = rng.multinomial(2**BITS - 1, P, size=size)
            counts[np.arange(size), true] += 1
            tables.append(counts)
            with np.errstate(divide="ignore"):
                logw += np.log(counts) - np.log(P)
        post = posterior(logw)
        for i, target in enumerate(true):
            common = np.flatnonzero(np.isfinite(logw[i]))
            assert target in common
            # Uniform prior only. Exact integer products avoid roundoff in ties.
            weights = {int(j): math.prod(int(t[i, j]) for t in tables) for j in common}
            peak = max(weights.values())
            tied = [j for j, w in weights.items() if w == peak]
            guess = int(post[i].argmax())
            optimum = peak / sum(weights.values())
            assert guess in tied
            assert math.isclose(float(post[i, guess]), optimum, rel_tol=1e-12)
            yield dict(trial=start + i + 1, choices=len(common), hit=guess == int(target),
                       exact_first_hit=min(tied) == int(target), tied=len(tied) > 1,
                       changed=guess != min(tied), best_probability=optimum)


def summarize(rows):
    n = len(rows)
    return dict(trials=n, original_hits=sum(x["hit"] for x in rows),
                mean_uniform_choice=round(math.fsum(1/x["choices"] for x in rows)/n, 12),
                mean_max_posterior=round(math.fsum(x["best_probability"] for x in rows)/n, 12),
                exact_ties=sum(x["tied"] for x in rows),
                exact_lowest_id_hits=sum(x["exact_first_hit"] for x in rows))


def main():
    rows = list(replay())
    total = summarize(rows)
    multiple = summarize([x for x in rows if x["choices"] > 1])
    by_size = {str(k): summarize([x for x in rows if x["choices"] == k])
               for k in sorted({x["choices"] for x in rows})}
    reference = simulate(P, BITS, TRIALS, np.random.SeedSequence(SEED), [1, 2, 4, 8])[-1]
    assert total["original_hits"] == reference["hits"]
    assert by_size["1"]["trials"] == reference["unique_intersection"]
    assert multiple["original_hits"] == total["original_hits"] - by_size["1"]["trials"]
    assert math.isclose(total["mean_max_posterior"], reference["mean_MAP"], abs_tol=1e-12)
    print(json.dumps(dict(python=platform.python_version(), numpy=np.__version__,
                          seed_sequence=SEED, types=TYPES, candidates=2**BITS, repeats=REPEATS,
                          all_trials=total, by_common_content_count=by_size, multiple=multiple,
                          changed_trials_one_based=[x["trial"] for x in rows if x["changed"]]),
                     indent=2))


if __name__ == "__main__":
    main()
