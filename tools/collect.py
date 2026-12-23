"""Export an allowlist of measurements, never whole experiment directories."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import shutil
import zipfile


def write(dest, rows):
    with dest.open("w", encoding="utf-8", newline="") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def export(root, out):
    out.mkdir(parents=True, exist_ok=False)
    baseline = root / "baseline/results/tt_baselines.csv"
    if baseline.exists():
        shutil.copyfile(baseline, out / "baselines.csv")
    curves, checks, counts, actions = [], [], [], []
    legacy = (root / "runs").is_dir()
    for run in sorted((root / "runs" if legacy else root).glob("amp_*")):
        if not (run / "complete").exists():
            continue
        if legacy:
            token = Path((run / "workdir").read_text().strip()).name
            if not token.startswith(run.name + "."):
                raise ValueError("Mismatched attempt")
            directory = run / "pvt_audit" / token
            log = gzip.open(run / (token + ".calls.gz"), "rt")
        else:
            directory = run / "audit"
            log = (run / "ngspice.calls").open()
        circuit, seed = run.name.rsplit("_s", 1)
        tag = dict(circuit=circuit, seed=int(seed))
        steps = read(run / "steps.csv")
        curves.extend({**tag, **row} for row in steps)
        with log as stream:
            phases = [line.split("\t")[2] for line in stream]
        if set(phases) - {"init", "train", "final", "pvt_audit"}:
            raise ValueError("Unexpected simulation phase")
        audit = (len((directory / "ngspice.calls").read_bytes().splitlines())
                 if legacy else phases.count("pvt_audit"))
        with zipfile.ZipFile(next(directory.glob("design_*.zip"))) as archive:
            design = json.loads(archive.read("design.json"))
        rows = read(directory / "pvt_metrics.csv")
        if any(r["circuit"] != circuit or r["design_id"] != design["id"] for r in rows):
            raise ValueError("Design mismatch")
        checks.extend({**tag, **row} for row in rows)
        actions.append(dict(**tag, design_id=design["id"], params=design["params"],
                            action_normalized=design["action_normalized"]))
        counts.append(dict(**tag, init=phases.count("init"), train=phases.count("train"),
                           final=phases.count("final"),
                           audit=audit))
    if not counts:
        raise ValueError("No completed runs")
    write(out / "training.csv", curves)
    write(out / "corners.csv", checks)
    write(out / "calls.csv", counts)
    (out / "designs.json").write_text(json.dumps(actions, indent=2, allow_nan=False) + "\n",
                                      encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Work root or legacy wsl_full directory")
    parser.add_argument("dest", type=Path, help="New output directory")
    args = parser.parse_args()
    export(args.source, args.dest)
