"""Export the first TT recommendation using the same variable order as AmpEnv."""
import json
import sys
from pathlib import Path

from circuit_config_loader import CircuitConfigLoader
from tools.evaluate_design import build_params


run_dir = Path(sys.argv[1]).resolve()
source = run_dir / "recommended_candidates_tt/recommended_candidates.json"
candidate = json.loads(source.read_text(encoding="utf-8"))[0]
cfg = CircuitConfigLoader().get_circuit_config("amp_smc")
names, _ = build_params(cfg, {})
params = {}
for name, value in zip(names, candidate["action_real"], strict=True):
    params[name] = int(value) if name.startswith("M_") else value

dest = run_dir / "candidate_1_params.json"
dest.write_text(json.dumps(params, indent=2) + "\n", encoding="utf-8")
print(f"Exported {len(params)} variables to {dest.name}")
for name in ("dcgain", "GBW", "phase_margin (deg)"):
    print(f"{name} = {candidate['performance'][name]}")
