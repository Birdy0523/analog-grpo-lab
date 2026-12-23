"""Re-run the saved GRPO candidate under the 21 conditions configured in AmpEnv."""
import json
import sys
from itertools import product
from pathlib import Path

import numpy as np
from circuit_config_loader import CircuitConfigLoader
from env_factory import make_env


run_dir = Path(sys.argv[1]).resolve()
source = run_dir / "recommended_candidates_tt/recommended_candidates.json"
candidate = json.loads(source.read_text(encoding="utf-8"))[0]
action = np.asarray(candidate["action_normalized"], dtype=np.float32)
config = CircuitConfigLoader().get_circuit_config("amp_smc")
env = make_env(config)
_, rewards, _, _, infos = env.parallel_step(action, enable_pvt=True)

names = ["tt_nominal"] + ["_".join(case) for case in product(
    ("ss", "fs", "tt", "sf", "ff"), ("1v62", "1v98"), ("-25C", "125C")
)]
info = infos[0]
corners = info.get("pvt_context", {}).get("per_corner", {})
if len(corners) != len(names):
    raise SystemExit(f"Expected 21 corner results, received {len(corners)}.")

print(f"{'Corner':<20} {'Gain (dB)':>10} {'GBW (MHz)':>10} {'PM (deg)':>10}")
for index, name in enumerate(names):
    result = corners[index]
    print(f"{name:<20} {result['dcgain']:>10.3f} "
          f"{result['GBW'] / 1e6:>10.3f} {result['phase_margin (deg)']:>10.3f}")

worst = info["pvt_selected_corner"]["index"]
print(f"Nominal TT reward = {corners[0]['reward']:.4f}")
print(f"Lowest reward = {rewards[0]:.4f} at {names[worst]}")
