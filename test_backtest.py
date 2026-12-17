import gzip
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from backtest import SAMPLE, read_ticks, simulate


class TickTests(unittest.TestCase):
    def setUp(self):
        self.ticks = list(read_ticks(SAMPLE, {}))

    def test_delayed_and_t1(self):
        result = simulate(self.ticks, fee_bps=0, slippage_bps=0)
        buy, sell = result["fills"]
        self.assertEqual(buy["side"], "BUY")
        self.assertEqual(buy["signal"], self.ticks[2].stamp)
        self.assertEqual(buy["fill"], self.ticks[3].stamp)
        self.assertEqual(sell["fill"], self.ticks[8].stamp)
        self.assertGreater(sell["fill"].date(), buy["fill"].date())
        self.assertEqual(result["blocked"]["t1"], 2)
        self.assertEqual(result["pnl"], Decimal("12"))
        self.assertEqual(result["position"], 0)

    def test_prefix_and_same_time(self):
        entire = simulate(self.ticks)
        for end in range(1, len(self.ticks) + 1):
            prefix = simulate(self.ticks[:end])
            expected = [f for f in entire["fills"] if f["fill"] <= self.ticks[end - 1].stamp]
            self.assertEqual(prefix["fills"], expected)
        changed = self.ticks.copy()
        changed[2] = replace(changed[2], price=Decimal("10"))
        self.assertEqual(simulate(changed[:4])["fills"], [])

    def test_mark_and_costs(self):
        day = simulate(self.ticks[:6], fee_bps=10, slippage_bps=10)
        self.assertEqual(day["position"], 100)
        self.assertEqual(day["equity"], 10000 - Decimal("1003") * Decimal("1.001")**2 + 999)
        self.assertLess(simulate(self.ticks)["pnl"], 12)

    def test_expiry_and_rejections(self):
        self.assertEqual(simulate(self.ticks[:3] + self.ticks[6:7])["blocked"]["expired"], 1)
        self.assertEqual(simulate(self.ticks[:4], capital=100)["blocked"]["cash"], 1)
        thin = self.ticks[:3] + [replace(self.ticks[3], volume=99)]
        self.assertEqual(simulate(thin)["blocked"]["volume"], 1)
        self.assertEqual(simulate(thin)["fills"], [])

    def test_invalid_data(self):
        for ticks in ([], reversed(self.ticks)):
            with self.assertRaises(ValueError):
                simulate(ticks)
        with self.assertRaises(ValueError):
            simulate(self.ticks, fee_bps="NaN")
        with self.assertRaises(ValueError):
            list(read_ticks(SAMPLE, {"volume": "absent"}))

    def test_gzip_mapping_and_symbol(self):
        with tempfile.TemporaryDirectory(dir=SAMPLE.parent) as root:
            p = Path(root) / "input.csv.gz"
            with gzip.open(p, "wt", encoding="utf-8-sig") as f:
                f.write("自然日,时间,价,量,万得代码\n20250102,93000123,102000,2,A\n20250102,93000456,102200,1,B\n")
            rows = read_ticks(p, {"price": "价", "volume": "量"}, 10000, 100)
            first = next(rows)
            self.assertEqual(first.price, Decimal("10.2"))
            self.assertEqual(first.volume, 200)
            self.assertEqual(first.stamp.microsecond, 123000)
            with self.assertRaisesRegex(ValueError, "单只证券"):
                next(rows)
