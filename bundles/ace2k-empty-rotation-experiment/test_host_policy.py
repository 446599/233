import unittest
from host_policy import eligible_slots


class EmptyRotationPolicyTest(unittest.TestCase):
    def snapshot(self, **overrides):
        base = dict(connected=True, drying=True, supported=True, gate_fresh=True,
                    gates=[0, 0, 0, 0], ownership_mask=0, uncertain_mask=0, motion_mask=0)
        base.update(overrides)
        return eligible_slots(**base)

    def test_only_empty_unowned_and_idle_slots(self):
        self.assertEqual(self.snapshot(gates=[0, 1, 0, 0], ownership_mask=4,
                                       uncertain_mask=0, motion_mask=8), (0,))

    def test_unknown_or_stale_evidence_does_not_spin(self):
        for change in (dict(connected=False), dict(drying=False), dict(supported=False),
                       dict(gate_fresh=False), dict(ownership_mask=None),
                       dict(uncertain_mask=None), dict(motion_mask=None),
                       dict(gates=[0, 0, 0])):
            with self.subTest(change=change):
                self.assertEqual(self.snapshot(**change), ())

    def test_unknown_gate_does_not_exclude_unrelated_slots(self):
        self.assertEqual(self.snapshot(gates=[None, 0, 2, 0], uncertain_mask=8), (1,))

    def test_all_empty_unowned_slots_are_eligible(self):
        self.assertEqual(self.snapshot(), (0, 1, 2, 3))


if __name__ == '__main__':
    unittest.main()
