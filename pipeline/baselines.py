"""Reproduce the paper's eight amplifier baselines in an isolated Linux checkout."""

import csv
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


CASES = ("amp_nmcf", "amp_nmcnr", "amp_acbc", "amp_affc", "amp_dfcfc1", "amp_dfcfc2", "amp_pfc", "amp_raffc")
ROOT = Path.cwd().parent
PROJECT = ROOT / "project"
RESULTS = ROOT / "results"
METRICS = ("dcgain_", "gain_bandwidth_product_", "phase_margin", "sr_rise", "sr_fall")
NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?"
SPICE_VALUE = re.compile(rf"^\s*({'|'.join(METRICS)})\s*=\s*({NUMBER})", re.M)


def run(args, cwd, dest, stem, timeout=180):
    print(f"$ cd {shlex.quote(str(cwd))} && {shlex.join(map(str, args))}", flush=True)
    with (dest / f"{stem}.stdout.txt").open("wb") as out, (dest / f"{stem}.stderr.txt").open("wb") as err:
        try:
            return subprocess.run(args, cwd=cwd, stdout=out, stderr=err, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return 124


def read_json_output(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    start = re.search(r"^\{", text, re.M)
    return json.JSONDecoder().raw_decode(text[start.start():])[0] if start else {}


def shipped_baseline(circuit, dest):
    source = PROJECT / "simulation_files" / circuit
    spice = f"AMP_{circuit.removeprefix('amp_').upper()}"
    sim = Path(shutil.copytree(source, source.with_name(f"{circuit}_shipped")))
    values = {}
    rc = []
    for name in ("ACDC", "Tran"):
        log = sim / f"{name}.log"
        rc.append(run(["ngspice", "-b", "-o", log.name, f"{spice}_{name}.cir"], sim, dest, name))
        if log.is_file():
            values.update({k: float(v) for k, v in SPICE_VALUE.findall(log.read_text(errors="replace"))})
    shutil.move(str(sim), dest / "shipped_spice")
    state = "ok" if not any(rc) and all(k in values for k in METRICS) else "incomplete"
    print(f"{circuit} shipped SPICE: {state}", flush=True)
    return state, values


def evaluator(circuit, dest, stem, overrides=()):
    rc = run([sys.executable, "tools/evaluate_design.py", "--circuit", circuit,
              "--json", *overrides], PROJECT, dest, stem)
    sim = PROJECT / "simulation_output/evaluate"
    if sim.is_dir():
        shutil.copytree(sim, dest / f"{stem}_spice")
    try:
        obj = read_json_output(dest / f"{stem}.stdout.txt")
    except (ValueError, KeyError):
        obj = {}
    if obj:
        (dest / f"{stem}.json").write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    keys = ("dcgain", "GBW", "phase_margin (deg)", "sr")
    info = obj.get("info", {})
    measures = all(isinstance(info.get(k), (int, float)) and math.isfinite(info[k]) for k in keys)
    ac_readable = measures and info["GBW"] > 0 and info["phase_margin (deg)"] != 0
    state = "ok" if rc == 0 and ac_readable else "incomplete"
    print(f"{circuit} {stem}: {state}", flush=True)
    return state, obj


def append_row(dest, row):
    table = dest / "tt_baselines.csv"
    with table.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(row))
        if file.tell() == 0:
            writer.writeheader()
        writer.writerow(row)


def main():
    RESULTS.mkdir()
    os.chdir(PROJECT)
    run(["ngspice", "-v"], PROJECT, RESULTS, "ngspice_version")
    run([sys.executable, "-V"], PROJECT, RESULTS, "python_version")
    config_status = run([sys.executable, "tools/validate_configs.py"], PROJECT, RESULTS, "validate_configs")
    print(f"Configurations: validator exit status {config_status}", flush=True)
    for circuit in CASES:
        dest = RESULTS / circuit
        dest.mkdir()
        state, raw = shipped_baseline(circuit, dest)
        eval_state, score = evaluator(circuit, dest, "yaml_tt")
        info = score.get("info", {})
        append_row(RESULTS, {
            "circuit": circuit, "shipped_measurements": state, "shipped_gain_db": raw.get("dcgain_"),
            "shipped_gbw_hz": raw.get("gain_bandwidth_product_"), "shipped_pm_deg": raw.get("phase_margin"),
            "shipped_sr_rise_v_per_us": raw.get("sr_rise"), "shipped_sr_fall_v_per_us": raw.get("sr_fall"),
            "yaml_measurements": eval_state, "yaml_gain_db": info.get("dcgain"), "yaml_gbw_hz": info.get("GBW"),
            "yaml_pm_deg": info.get("phase_margin (deg)"), "yaml_reward": score.get("reward"),
            "yaml_warnings": " | ".join(score.get("warnings", [])),
        })


if __name__ == "__main__":
    main()
