import unittest
from fixture import fixture
from geometry import analyze,check
class Tests(unittest.TestCase):
    def test_rules(self):
        for gap,status in [(-5,'clash'),(0,'contact'),(65,'clearance'),(100,'clear'),(110,'clear')]:
            with self.subTest(gap=gap):
                out=check(*fixture(gap).Solids(),100)
                self.assertEqual(out['status'],status)
                self.assertAlmostEqual(out['gap'],max(gap,0))
                if gap<0:self.assertGreater(out['overlap'],0)
    def test_step(self):
        self.assertAlmostEqual(analyze('samples/gap_65.step',100)['pairs'][0]['deficit'],35)
    def test_bad_rule(self):
        with self.assertRaises(ValueError):analyze('unused',float('nan'))
