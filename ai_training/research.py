import argparse
import json
import statistics
from pathlib import Path

import numpy as np

import train

OLD = ["--lr", "0.003", "--short-steps", "0"]
NEW = {"per_head_muon": ["--per-head-muon"], "ema": ["--ema", "0.99"], "deeper": ["--layers", "6"]}
HYPOTHESES = {
    "baseline": [],
    "higher_muon_lr": ["--muon-lr", "0.04"],
    "higher_adam_lr": ["--lr", "0.006"],
    "short_context_first": ["--short-steps", "0.5"],
    "lr_and_short_context": ["--lr", "0.006", "--short-steps", "0.5"],
    "bigger_batch": ["--batch-size", "64"],
    "smaller_batch": ["--batch-size", "16"],
}


def arguments(name, chosen):
    if any(n in NEW for n in chosen):
        return [] if name == "baseline" else NEW[name]
    return OLD + HYPOTHESES[name]


def score(history, budget):
    return float(np.interp(budget, [h["seconds"] for h in history], [h["bits_per_byte"] for h in history]))


def verdict(baseline, candidate):
    gain = statistics.mean(baseline) - statistics.mean(candidate)
    wins = max(candidate) < min(baseline)
    return gain, "keep" if wins else "not proven"


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--out", default="runs/research")
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--seeds", type=int, default=3)
    p.add_argument("--only", nargs="*", choices=list(HYPOTHESES) + list(NEW), default=list(NEW))
    p.add_argument("--first-seed", type=int, default=0)
    args = p.parse_args(argv)
    if any(n in NEW for n in args.only) and any(n in HYPOTHESES for n in args.only):
        raise SystemExit("do not mix experiments on the old and the current defaults")
    names = ["baseline"] + [n for n in args.only if n != "baseline"]
    results = {n: [] for n in names}
    for seed in range(args.first_seed, args.first_seed + args.seeds):
        for name in names:
            history = train.main(["--data", args.data, "--out", f"{args.out}/{name}-{seed}", "--seed", str(seed),
                                  "--max-seconds", str(args.seconds), "--steps", "1000000",
                                  "--eval-every", "25"] + arguments(name, args.only))
            results[name].append(score(history, args.seconds))
    for name in names:
        gain, decision = verdict(results["baseline"], results[name])
        values = " ".join(f"{v:.3f}" for v in results[name])
        print(f"{name:22s} {values}  mean {statistics.mean(results[name]):.3f}  gain {gain:+.3f}  "
              f"{'' if name == 'baseline' else decision}")
    Path(args.out, "results.json").write_text(json.dumps(results))


if __name__ == "__main__":
    main()
