import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pipeline")]
from report import build, summarize, read
from paired import compare
from lab import jobs, extract_steps

DATA = ROOT / "data"


class AuditTests(unittest.TestCase):
    def test_replay_identity(self):
        rows = read(DATA / "recommendations.csv")
        self.assertEqual(len(rows), 102)
        self.assertEqual(sum(r["stage"] == "verified_pvt" for r in rows), 60)
        chosen = {(r["circuit"], int(r["seed"])): json.loads(r["action_normalized"])
                  for r in rows if r["stage"] == "verified_pvt" and r["rank"] == "1"}
        for design in json.loads((DATA / "designs.json").read_text()):
            self.assertEqual(design["action_normalized"], chosen[design["circuit"], design["seed"]])

    def test_archive(self):
        rows = build(DATA)
        self.assertEqual(len(rows), 9)
        self.assertEqual(sum(r["calls"] for r in rows), 461564)
        self.assertEqual(sum(r["readable"] for r in rows), 167)
        self.assertEqual(sum(r["verdict"] == "review" for r in rows), 2)
        self.assertFalse(any(r["verdict"] == "pass" for r in rows))
        self.assertEqual([{k: str(v) for k, v in r.items()} for r in rows], read(DATA / "summary.csv"))

    def test_missing_and_duplicate(self):
        rows = read(DATA / "corners.csv")[:21]
        for invalid in (rows[:-1], rows[:-1]+rows[:1]):
            with self.assertRaises(ValueError):
                summarize(invalid)

    def test_consistency(self):
        rows = read(DATA / "corners.csv")[:21]
        rows[0]["pm_deg"] = "nan"
        with self.assertRaises(ValueError):
            summarize(rows)

    def test_pairs(self):
        data = read(DATA / "corners.csv")
        rows, stats = compare(data, "amp_nmcf", 42, 43)
        self.assertEqual(len(rows), 21)
        self.assertGreater(stats["tail_b"], stats["tail_a"])
        self.assertEqual(stats["lost_pm"], 0)
        with self.assertRaises(ValueError):
            compare(data, "amp_pfc", 42, 42)

    def test_resume(self):
        def step(i, r):
            return f"Step {i} Summary:\n  Mean Training Reward: {r} ± 0\n  PM Feasible Rate: 50.00%\n"
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            (folder / "train.log").write_text(step(1, -1)+step(2, -8)+
                "[OK] Restored 1 completed steps\n"+step(2, -3))
            self.assertEqual(extract_steps(folder), [1, 2])
            self.assertEqual(float(read(folder / "steps.csv")[-1]["mean_training_reward"]), -3)

    def test_accounting(self):
        self.assertEqual(len(set(jobs())), 80)
        self.assertEqual(len(read(DATA / "baselines.csv")), 8)
        self.assertEqual(sum(int(r["calls"]) for r in read(DATA / "ledger.csv")), 484820)
        self.assertEqual(len(read(DATA / "partial/nmcnr_43.csv")), 23)
        self.assertEqual(len(json.loads((DATA / "designs.json").read_text())), 9)
