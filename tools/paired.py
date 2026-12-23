"""Compare two audited designs on matched corners, with a downside-risk gate."""
import argparse
from math import ceil
from pathlib import Path
from collect import read, write
from report import GRID, summarize


def compare(data, circuit, old, new):
    def group(seed):
        rows = [r for r in data if r["circuit"] == circuit and int(r["seed"]) == seed]
        if summarize(rows)["readable"] != len(GRID):
            raise ValueError("Resolve missing measurements before paired analysis")
        if len({r["design_id"] for r in rows}) != 1:
            raise ValueError("Ambiguous design")
        return {r["corner"]: r for r in rows}

    a, b = group(old), group(new)
    rows = []
    for corner in sorted(GRID):
        left, right = a[corner], b[corner]
        row = dict(circuit=circuit, seed_a=old, seed_b=new, corner=corner)
        for metric in ("env_reward", "pm_deg", "gbw_hz", "power_mw_author"):
            row["delta_" + metric] = round(float(right[metric]) - float(left[metric]), 10)
        rows.append(row)
    n = ceil(len(rows) / 5)

    def tail(x):
        scores = sorted(float(r["env_reward"]) for r in x.values())
        return sum(scores[:n]) / n

    wins = sum(r["delta_env_reward"] > 0 for r in rows)
    pm_losses = sum(a[k]["pm_45_90"] == "True" and b[k]["pm_45_90"] != "True" for k in GRID)
    retain = wins > len(rows) / 2 and tail(b) > tail(a) and not pm_losses
    return rows, dict(wins=wins, tail_n=n, tail_a=round(tail(a), 6), tail_b=round(tail(b), 6),
                      lost_pm=pm_losses, prioritize_for_review=retain)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path(__file__).resolve().parents[1] / "data/corners.csv")
    p.add_argument("--circuit", default="amp_nmcf")
    p.add_argument("--seeds", type=int, nargs=2, default=(42, 43))
    p.add_argument("--out", type=Path, default=Path("paired.csv"))
    args = p.parse_args()
    result, summary = compare(read(args.input), args.circuit, *args.seeds)
    write(args.out, result)
    print(summary)
