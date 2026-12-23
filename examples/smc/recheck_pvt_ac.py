"""Re-run the generated PVT netlists with two diagnostic coupling capacitors."""
import re
import subprocess
import tempfile
from pathlib import Path


root = Path.cwd()
decks = sorted((root / "simulation_output/action_0").glob("*/AMP_SMC_ACDC.cir"))
if len(decks) != 21:
    raise SystemExit(f"需要 21 份 PVT 网表，找到 {len(decks)} 份。")

output = Path(tempfile.mkdtemp(prefix="pvt-ac-recheck.", dir=root))
pattern = re.compile(r"^\s*(dcgain_|gain_bandwidth_product_|phase_margin)\s*=\s*(\S+)", re.M)
print(f"日志目录 {output}")
print(f"{'Corner':<18} {'Cin':>4} {'Gain (dB)':>12} {'GBW (MHz)':>12} {'PM (deg)':>12}")

for deck in decks:
    title, body = deck.read_text().split("\n", 1)
    original = "Cin opout_dc signal_in 1T"
    if body.count(original) != 1:
        raise SystemExit(f"找不到唯一的 Cin 修改位置 {deck}")
    for cap in ("1m", "10m"):
        folder = output / deck.parent.name / cap
        folder.mkdir(parents=True)
        updated = body.replace(original, f"Cin opout_dc signal_in {cap}", 1)
        (folder / "probe.cir").write_text(f"{title}\n.options sparse\n{updated}")
        result = subprocess.run(
            ["ngspice", "-b", "-o", "ACDC.log", "probe.cir"],
            cwd=folder, stdout=subprocess.DEVNULL,
        )
        log = folder / "ACDC.log"
        values = dict(pattern.findall(log.read_text())) if result.returncode == 0 and log.exists() else {}
        row = []
        for key, scale in (("dcgain_", 1), ("gain_bandwidth_product_", 1e6), ("phase_margin", 1)):
            row.append(f"{float(values[key]) / scale:.6g}" if key in values else "NA")
        print(f"{deck.parent.name:<18} {cap:>4} {row[0]:>12} {row[1]:>12} {row[2]:>12}")
