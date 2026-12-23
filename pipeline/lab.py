"""Isolated, opt-in launcher for Linux. Plan and prepare do not simulate."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REV = "10093e3496ef2c7d06494d91d131b0cc5de6c25b"
CIRCUITS = ["amp_" + c for c in "nmcf nmcnr acbc affc dfcfc1 dfcfc2 pfc raffc".split()]


def jobs():
    for seed in range(42, 52):
        for circuit in CIRCUITS:
            yield circuit, seed


def prepare(source, work, circuit, seed):
    """Build a private runtime tree, leaving upstream and the PDK untouched."""
    rev = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if rev != REV:
        raise ValueError("Use the pinned upstream revision")
    pdk = source / "simulation_files/sky130_pdk"
    if not (pdk / "libs.tech/ngspice/corners/tt.spice").is_file():
        raise FileNotFoundError("Missing sky130 models")
    project = work / "project"
    project.mkdir()
    for file in source.glob("*.py"):
        shutil.copy2(file, project)
    for part in ("tools", "circuit_configs", *("simulation_files/" + c for c in CIRCUITS)):
        shutil.copytree(source / part, project / part, ignore=shutil.ignore_patterns("__pycache__"))
    (project / "simulation_files/sky130_pdk").symlink_to(pdk, target_is_directory=True)
    # Transform only the isolated checkout. Fail closed on changed interfaces.
    def edit(name, pattern, replacement):
        target = project / name
        content, n = re.subn(pattern, replacement, target.read_text(encoding="utf-8"))
        if n != 1:
            raise ValueError(f"Unexpected upstream match count in {name}: {n}")
        target.write_text(content, encoding="utf-8")
    edit("AmpEnv.py", r"if proc != 'tt':", "if volt is not None and temp is not None:")
    edit("grpo.py", r"\bseed=42,", f"seed={seed},")
    edit("grpo.py", r"for step in range\(1, num_steps \+ 1\):",
         "for step in range(getattr(self, '_lab_completed', 0) + 1, num_steps + 1):")
    bindir = work / "bin"
    bindir.mkdir()
    shim = bindir / "ngspice"
    shutil.copyfile(HERE / "ngspice", shim)
    shim.chmod(0o755)
    metadata = dict(upstream=rev, circuit=circuit, seed=seed,
                    code={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in project.glob("*.py")})
    (work / "manifest.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def extract_steps(work):
    history = {}
    for line in (work / "train.log").read_text(errors="replace").splitlines():
        restore = re.match(r"\[OK\] Restored (\d+) completed", line)
        if restore:
            history = {k: v for k, v in history.items() if k <= int(restore[1])}
        step = re.match(r"Step (\d+) Summary:", line)
        if step:
            index = int(step[1])
        if line.startswith("  Mean Training Reward:"):
            mean = float(line.split()[3])
        if line.startswith("  PM Feasible Rate:"):
            history[index] = (mean, float(line.split()[-1].rstrip("%")))
    tmp = work / "steps.tmp"
    with tmp.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["step", "mean_training_reward", "pm_feasible_percent"])
        for i in sorted(history):
            w.writerow([i, *history[i]])
    tmp.replace(work / "steps.csv")
    return sorted(history)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["plan", "prepare", "baseline", "train", "resume", "audit", "replay"])
    p.add_argument("--source", type=Path, default=Path("../AnalogGym-Opt"))
    p.add_argument("--out", type=Path, default=Path("work"))
    p.add_argument("--index", type=int, choices=range(80), default=0)
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    if args.mode == "plan":
        for i, (c, s) in enumerate(jobs()):
            print(i, c, s)
        return
    if args.workers < 1:
        p.error("workers must be positive")
    c, s = list(jobs())[args.index]
    root = args.out.resolve()
    name = f"{c}_s{s}"
    if args.mode == "baseline":
        name = "baseline"
    elif args.mode == "replay":
        name = "replay_" + name
    work = root / name
    root.mkdir(parents=True, exist_ok=True)
    if args.mode in ("prepare", "baseline", "train", "replay"):
        work.mkdir()
        prepare(args.source.resolve(), work, c, s)
        if args.mode == "prepare":
            return
    import fcntl
    with (work / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        meta = json.loads((work / "manifest.json").read_text())
        project = work / "project"
        if (meta["circuit"], meta["seed"], meta["upstream"]) != (c, s, REV):
            raise RuntimeError("Work directory mismatch")
        for file, digest in meta["code"].items():
            if hashlib.sha256((project / file).read_bytes()).hexdigest() != digest:
                raise RuntimeError("Changed runtime source")
        spice = shutil.which("ngspice")
        if not spice:
            raise FileNotFoundError("Install ngspice first")
        env = dict(os.environ, AG_SEED=str(s), AG_CIRCUIT=c, AG_WORKERS=str(args.workers),
                   PYTHONHASHSEED=str(s), AG_PHASE="init", MPLBACKEND="Agg",
                   REAL_NGSPICE=str(Path(spice).resolve()), PYTHONPATH=str(project),
                   AG_COUNT=str(work / "ngspice"), PATH=str(work / "bin") + os.pathsep + os.environ["PATH"])
        for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            env[var] = "1"

        def call(script, *options):
            with (work / ("train.log" if script == "seed" else script + ".log")).open("a") as log:
                subprocess.run([sys.executable, "-u", str(HERE / (script + ".py")), *options],
                               env=env, cwd=project, stdout=log, stderr=subprocess.STDOUT, check=True,
                               pass_fds=(lock.fileno(),))

        if args.mode == "baseline":
            env["AG_PHASE"] = "baseline"
            call("baselines")
            return
        if args.mode in ("train", "resume"):
            if (work / "complete").exists():
                raise RuntimeError("Already complete")
            env["LAB_RESUME"] = str(int(args.mode == "resume"))
            try:
                call("seed", "--circuit", c, "--steps", "500", "--pvt-mode", "proxy")
            finally:
                indices = extract_steps(work)
            if indices != list(range(1, 501)) or "GRPO training script complete" not in (work / "train.log").read_text():
                raise RuntimeError("Incomplete training")
            (work / "complete").touch()
        if args.mode == "replay":
            data = json.loads((HERE.parent / "data/designs.json").read_text())
            item = next(r for r in data if r["circuit"] == c and r["seed"] == s)
            archive = work / "input"
            sub = archive / "recommended_candidates_tt"
            sub.mkdir(parents=True)
            (sub / "recommended_candidates.json").write_text(json.dumps([item]))
        else:
            if not (work / "complete").exists():
                raise RuntimeError("No completed run")
            archive = project / (work / "archive.txt").read_text().strip()
        call("audit", "--project", str(project), "--archive", str(archive), "--circuit", c,
             "--out", str(work / "audit"), "--workers", str(args.workers))
        if args.mode == "replay":
            with (work / "audit/pvt_metrics.csv").open() as stream:
                ids = [r["design_id"] for r in csv.DictReader(stream)]
            if ids != [item["design_id"]] * 21:
                raise RuntimeError("Physical sizing differs from published example")


if __name__ == "__main__":
    main()
