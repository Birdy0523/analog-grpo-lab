"""Read candidate lists without extracting files or unpickling training state."""
import argparse
import json
import math
from pathlib import Path
import tarfile
from collect import write


def records(circuit, seed, stage, items):
    for rank, item in enumerate(items, 1):
        result = dict(circuit=circuit, seed=seed, stage=stage, rank=rank)
        for field in ("candidate_source", "training_reward", "pm_feasible", "pm_violation"):
            result[field] = item.get(field)
        for field in ("action_real", "action_normalized"):
            action = item.get(field)
            if action and not all(math.isfinite(v) for v in action):
                raise ValueError("Invalid action")
            result[field] = json.dumps(action, separators=(",", ":")) if action else ""
        yield result


def collect(root):
    rows = []
    for run in sorted((root / "runs").glob("amp_*")):
        if not (run / "complete").exists():
            continue
        circuit, seed = run.name.rsplit("_s", 1)
        name = Path((run / "workdir").read_text().strip()).name
        if not name.startswith(run.name + "."):
            raise ValueError("Mismatched attempt")
        with tarfile.open(run / (name + ".tar.gz")) as archive:
            for item in archive:
                path = Path(item.name)
                if item.isfile() and path.name == "recommended_candidates.json":
                    stage = path.parent.name.removeprefix("recommended_candidates_")
                    if stage in ("tt", "verified_pvt"):
                        rows.extend(records(circuit, seed, stage, json.load(archive.extractfile(item))))
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="Legacy wsl_full root")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    write(args.out, collect(args.source))
