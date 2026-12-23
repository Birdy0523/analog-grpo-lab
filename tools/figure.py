"""A matched-corner plot generated from audited values only."""
from pathlib import Path
import argparse
from collect import read
from paired import compare


def figure(data):
    pairs, stats = compare(data, "amp_nmcf", 42, 43)
    order = sorted((r["corner"] for r in pairs), key=lambda name: (name != "tt_nominal", name))
    reward = {(r["corner"], int(r["seed"])): float(r["env_reward"])
              for r in data if r["circuit"] == "amp_nmcf"}
    xmin = min(-3, int(min(reward.values())) - 1)
    xmax = max(0, int(max(reward.values())) + 1)

    def x(value):
        return round(205 + (value - xmin) * 625 / (xmax - xmin), 1)

    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 750" role="img">',
           '<title>NMCF absolute environment rewards by seed and corner</title>',
           '<rect width="900" height="750" fill="#fafbfc"/>',
           '<g font-family="system-ui,sans-serif" fill="#152b3d">',
           '<text x="30" y="44" font-size="26" font-weight="700">NMCF  /  Environment reward by corner</text>',
           f'<text x="31" y="77" font-size="16">Seed 43 scores higher in {stats["wins"]}/21 conditions. Target ≥ 0.</text>',
           '<text x="645" y="77" font-size="17" fill="#ab4809">● 42</text>',
           '<text x="743" y="77" font-size="17" fill="#006e69">● 43</text>']
    for tick in range(xmin, xmax + 1):
        pos = x(tick)
        color = "#465a6b" if tick == 0 else "#dce2e8"
        svg.append(f'<path d="M{pos} 120V710" stroke="{color}"/>')
        svg.append(f'<text x="{pos}" y="111" text-anchor="middle">{tick}</text>')
    for i, name in enumerate(order):
        y = 135 + i*28
        a, b = [x(reward[name, s]) for s in (42, 43)]
        svg.extend([f'<text x="31" y="{y+5}" font-size="15">{name}</text>',
                    f'<path d="M{a} {y}H{b}" stroke="#a2b1bd" stroke-width="2"/>',
                    f'<circle cx="{a}" cy="{y}" r="5" fill="#ab4809"/>',
                    f'<circle cx="{b}" cy="{y}" r="5" fill="#006e69"/>'])
    return "\n".join(svg + ["</g></svg>"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("nmcf.svg"))
    args = p.parse_args()
    args.out.write_text(figure(read(Path(__file__).resolve().parents[1] / "data/corners.csv")),
                        encoding="utf-8")
