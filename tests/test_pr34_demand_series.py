"""PR #34: the monthly demand series published for the dashboard sparklines.

planner_minmax.compute() carries each page row's 'm' (monthly units, oldest
first) on PlannerRow.m, and publish.build_minmax_rows() writes it to
details['m'] (rounded, ints where whole) or leaves the key out when there is
no usable series. Made-up data only (the shared made-up planner fixture and
'Yard A' / 'TST-n' rows)."""
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import planner_minmax as PM  # noqa: E402
from planner import publish as P  # noqa: E402
from planner.planner_minmax import PlannerRow  # noqa: E402

PAGE = os.path.join(HERE, 'fixtures', 'planner_minmax', 'planner_fixture.html')


def one(m, **kw):
    r = PlannerRow('Yard A', 'TST-1', 2, 6, True, abc='A', role='hub', dwF=1.5, **kw)
    r.m = m
    return P.build_minmax_rows(1, [r])[0]


class TestDemandSeries(unittest.TestCase):

    def test_rounding_and_ints(self):
        out = P.demand_series([1.0, 2.5, 3.333333, 0, 7])
        self.assertEqual(out, [1, 2.5, 3.33, 0, 7])
        self.assertIsInstance(out[0], int)
        self.assertIsInstance(out[3], int)
        self.assertIsInstance(out[2], float)
        self.assertEqual(P.demand_series([2.999, 0.004]), [3, 0])
        self.assertIsInstance(P.demand_series([2.999, 0.004])[0], int)

    def test_unusable_series_omitted(self):
        for bad in (None, 'abc', 5, {}, [], [3], [0, 0, 0], [0.0, 0.001],
                    [1, 'x'], [1, None], [1, True], [1, float('nan')], [1, float('inf')]):
            with self.subTest(bad=bad):
                self.assertIsNone(P.demand_series(bad))

    def test_publish_writes_details_m(self):
        row = one([0, 1.25, 10.0, 3.456])
        self.assertEqual(row['details']['m'], [0, 1.25, 10, 3.46])
        # existing keys unchanged alongside it
        self.assertEqual(row['details']['role'], 'hub')
        self.assertEqual(row['details']['dwF'], 1.5)
        json.dumps(row, allow_nan=False)

    def test_publish_omits_unusable(self):
        for bad in (None, [], [4], [0] * 24, [1, 'x'], [1, float('nan')]):
            with self.subTest(bad=bad):
                self.assertNotIn('m', one(bad)['details'])

    def test_details_unchanged_without_series(self):
        r = PlannerRow('Yard A', 'TST-1', 2, 6, True, role='spoke', hub='Dept', g='G', lg='LG',
                       dwF=1.0, ss=2.0, lot=3.0)
        d = P.build_minmax_rows(1, [r])[0]['details']
        self.assertEqual(set(d), {'role', 'hub', 'g', 'lg', 'dwF', 'ss', 'lot'})

    def test_dict_records_still_work(self):
        rows = P.build_minmax_rows(1, [{'yard': 'Yard A', 'code': 'TST-2', 'min': 1, 'max': 2,
                                        'stock': True, 'm': [1, 2]}])
        self.assertEqual(rows[0]['details'], {'m': [1, 2]})
        rows = P.build_minmax_rows(1, [{'yard': 'Yard A', 'code': 'TST-3', 'min': 1, 'max': 2,
                                        'stock': True}])
        self.assertEqual(rows[0]['details'], {})

    def test_as_dict_unchanged(self):
        r = PlannerRow('Yard A', 'TST-1', 1, 2, True)
        r.m = [1, 2]
        self.assertNotIn('m', r.as_dict())


class TestComputeCarriesSeries(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.page = PM.load_planner_page(PAGE)
        cls.out = PM.compute(cls.page)
        cls.rows, _ = PM.engine_rows(cls.page)

    def test_rows_carry_page_series(self):
        engine = {(r['y'], PM.code_key(r['c'])): r for r in self.rows}
        n = 0
        for key, pr in self.out.items():
            src = engine[key]
            self.assertEqual(pr.m, src.get('m'))
            self.assertEqual(len(pr.m), len(self.page.data['months']))
            n += 1
        self.assertGreater(n, 0)

    def test_synthetic_hub_is_network_sum(self):
        syn = [pr for pr in self.out.values() if pr.syn]
        self.assertTrue(syn, 'fixture has synthetic hub rows')
        for pr in syn:
            spokes = [r for r in self.rows if r.get('role') == 'spoke'
                      and PM.code_key(r['c']) == PM.code_key(pr.code)
                      and r.get('hubY') == pr.yard]
            self.assertTrue(spokes)
            want = [sum(r['m'][i] for r in spokes) for i in range(len(pr.m))]
            for a, b in zip(pr.m, want):
                self.assertTrue(math.isclose(a, b, abs_tol=1e-9))

    def test_real_hub_keeps_own_history(self):
        page_rows = {(r['y'], PM.code_key(r['c'])): r for r in self.page.data['rows']}
        hubs = [pr for pr in self.out.values() if pr.role == 'hub' and not pr.syn]
        self.assertTrue(hubs)
        for pr in hubs:
            self.assertEqual(pr.m, page_rows[(pr.yard, PM.code_key(pr.code))]['m'])

    def test_publish_from_compute(self):
        rows = P.build_minmax_rows(1, self.out)
        with_m = [r for r in rows if 'm' in r['details']]
        self.assertTrue(with_m)
        for r in rows:
            m = r['details'].get('m')
            if m is not None:
                self.assertGreaterEqual(len(m), 2)
                self.assertTrue(any(m))
        json.dumps(rows, allow_nan=False)


if __name__ == '__main__':
    unittest.main()
