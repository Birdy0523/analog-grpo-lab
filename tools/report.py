"""No dependencies. Rebuild the evidence table and reject incomplete groups."""
from collections import defaultdict
from itertools import product
from pathlib import Path
import argparse
import json
import math
from collect import read, write

GRID = {"tt_nominal"} | {"_".join(x) for x in product(
    ("ff", "fs", "sf", "ss", "tt"), ("1v62", "1v98"), ("-25C", "125C"))}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def key(row):
    return row["circuit"], int(row["seed"])


def summarize(rows):
    require(len(rows) == 21 and {r["corner"] for r in rows} == GRID, "bad PVT grid")
    valid = []
    for row in rows:
        if row["status"] == "inspect_raw":
            require(bool(row["issues"]) and not row["pm_deg"] and not row["env_reward"],
                    "invalid corner must be flagged and masked")
            continue
        require(row["status"] == "readable" and not row["issues"], "invalid status")
        pm, score = float(row["pm_deg"]), float(row["env_reward"])
        require(math.isfinite(pm) and math.isfinite(score), "invalid measurement")
        require(str(45 <= pm <= 90) == row["pm_45_90"], "PM flag mismatch")
        require(str(score >= 0) == row["env_targets_met"], "reward flag mismatch")
        valid.append(row)
    complete = len(valid) == 21
    worst = min(valid, key=lambda r: float(r["env_reward"])) if complete else {}
    passed = sum(r["env_targets_met"] == "True" for r in valid)
    # A missing corner must never improve a worst-case score.
    return dict(readable=len(valid), pm_pass=sum(r["pm_45_90"] == "True" for r in valid),
                reward_pass=passed, worst_corner=worst.get("corner", ""),
                worst_reward=worst.get("env_reward", ""),
                verdict=("review" if not complete else "pass" if passed == 21 else "below_target"))


def build(root):
    traces, checks = defaultdict(list), defaultdict(list)
    for r in read(root / "training.csv"):
        traces[key(r)].append(r)
    for r in read(root / "corners.csv"):
        checks[key(r)].append(r)
    runs = read(root / "calls.csv")
    actions = json.loads((root / "designs.json").read_text(encoding="utf-8"))
    designs = {key(r): r["design_id"] for r in actions}
    require(set(designs) == set(traces) == set(checks) == set(map(key, runs))
            and len(runs) == len(designs) == len(actions), "run mismatch")
    result = []
    for run in runs:
        k = key(run)
        hist = traces[k]
        require([int(r["step"]) for r in hist] == list(range(1, 501)), "missing or replayed steps")
        require({r["design_id"] for r in checks[k]} == {designs[k]}, "design mismatch")
        require(int(run["audit"]) == 42, "incomplete replay")
        rewards = [float(r["mean_training_reward"]) for r in hist]
        rates = [float(r["pm_feasible_percent"]) for r in hist]
        require(all(map(math.isfinite, rewards)) and all(0 <= p <= 100 for p in rates), "bad series")
        total = sum(int(run[f]) for f in ("init", "train", "final", "audit"))
        result.append(dict(circuit=k[0], seed=k[1], design_id=designs[k], calls=total,
                           delta_reward_50=round((sum(rewards[-50:])-sum(rewards[:50]))/50, 5),
                           last50_pm_pct=round(sum(rates[-50:])/50, 3), **summarize(checks[k])))
    return sorted(result, key=lambda r: (r["seed"], r["circuit"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    parser.add_argument("--out", type=Path, default=Path("summary.csv"))
    args = parser.parse_args()
    rows = build(args.data)
    write(args.out, rows)
    print("Completed runs:", len(rows), "Calls including audits:", sum(r["calls"] for r in rows))
    print("21/21 reward passes:", sum(r["verdict"] == "pass" for r in rows))
