"""Tests for PR #30: SV 782/785/786 optional load, pairs.txt reconciliation,
and planner/rebuild_minmax_data.py (all made-up item codes and labels).
"""
import csv
import os
import unittest

from bistrack import smartviews
from planner import planner_minmax as pm
from planner import rebuild_minmax_data as rb
from scripts import probe_smartviews as probe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _dem_row(branch='19', code='TST-A', desc='Test Item', grp='Test Group',
             unit='EA', q52=520, sd=3.0, orders=20, sales=5200, cost=2600,
             t13=130, t13p=120, last_sold='12/10/2026', monthly=None):
    row = {
        'Branch Code': branch, 'Product Code': code, 'Description': desc,
        'Product Group': grp, 'Stock Unit': unit,
        'Units 52 Wk': str(q52), 'Weekly Std Dev': str(sd),
        'Orders 52 Wk': str(orders), 'Sales 52 Wk': str(sales),
        'Cost 52 Wk': str(cost), 'Units Last 13 Wk': str(t13),
        'Units Same 13 Wk LY': str(t13p), 'Last Sold': last_sold,
    }
    vals = monthly if monthly is not None else [20.0] * 24
    for col, v in zip(rb.MONTH_COLS, vals):
        row[col] = str(v)
    return row


def _stock_row(branch='19', code='TST-A', avg_cost='4.50', unit='EA', sup=''):
    return {
        'Branch Code': branch, 'Product Code': code, 'Actual': '100',
        'On Order': '0', 'Min': '50', 'Max': '100',
        'Average Cost': str(avg_cost), 'Stock Unit': unit, 'Main Supplier': sup,
    }


def _lt_row(branch='19', code='TST-A', sup='TST-SUP-A', po_lines=10,
            asap=6, med=8.0, p90=15.0, lot=50):
    return {
        'Branch Code': branch, 'Product Code': code, 'Supplier': sup,
        'PO Lines Received': str(po_lines), 'ASAP PO Lines': str(asap),
        'Lead Days Median': str(med), 'Lead Days Slow 1 in 10': str(p90),
        'Usual Receipt Qty': str(lot), 'Order-Ahead PO Lines': '0',
        'Order-Ahead On Time': '0',
    }


class TestRebuildMinmaxData(unittest.TestCase):
    def test_legacy_merge_global_and_yard_specific(self):
        dem = [
            _dem_row('19', 'TST-NEW', desc='Canonical Desc', q52=260, sd=3.0, orders=10,
                     sales=2600, cost=1300, last_sold='11/01/2026', monthly=[10.0] * 24),
            _dem_row('19', 'TST-OLD', desc='Legacy Desc', q52=260, sd=4.0, orders=8,
                     sales=2600, cost=1300, last_sold='12/15/2026', monthly=[5.0] * 24),
            _dem_row('11', 'TST-GW-OLD', desc='GW Legacy', q52=104, sd=2.0, orders=6,
                     sales=1040, cost=520, last_sold='12/01/2026', monthly=[4.0] * 24),
        ]
        merges = [
            {'yard': 'ALL', 'item': 'TST-NEW', 'history_from_item': 'TST-OLD', 'status': 'active'},
            {'yard': 'Glenwood Springs', 'item': 'TST-GW-NEW', 'history_from_item': 'TST-GW-OLD', 'status': 'active'},
            {'yard': 'ALL', 'item': 'TST-IGNORED', 'history_from_item': 'TST-NEW', 'status': 'retired'},
        ]
        data = rb.rebuild_minmax_data([], dem, [], history_merges=merges, today='2026-12-17')
        by_key = {(r['y'], r['c']): r for r in data['rows']}
        self.assertIn(('Grand Junction', 'TST-NEW'), by_key)
        self.assertNotIn(('Grand Junction', 'TST-OLD'), by_key)
        r = by_key[('Grand Junction', 'TST-NEW')]
        self.assertEqual(r['d'], 'Canonical Desc')
        self.assertEqual(r['dw'], 10.0)
        self.assertEqual(r['sd'], 5.0)
        self.assertEqual(r['h'], 18)
        self.assertEqual(r['ls'], '2026-12-15')
        self.assertEqual(r['m'][0], 15.0)
        self.assertIn(('Glenwood Springs', 'TST-GW-NEW'), by_key)

    def test_five_step_lead_time_fallback_and_clamping(self):
        dem = [_dem_row('19', f'TST-{i}') for i in range(1, 8)]
        lt = [
            _lt_row('19', 'TST-1', sup='SUP-A', po_lines=10, asap=5, med=1.0, p90=2.0),
            _lt_row('19', 'TST-2', sup='SUP-B', po_lines=2, asap=2, med=10.0, p90=14.0),
            _lt_row('11', 'TST-2', sup='SUP-B', po_lines=5, asap=4, med=10.0, p90=14.0),
            _lt_row('19', 'TST-3', sup='SUP-A', po_lines=3, asap=0, med='', p90=''),
            _lt_row('19', 'TST-4', sup='SUP-C', po_lines=2, asap=2, med=6.0, p90=11.0),
            _lt_row('19', 'TST-5', sup='SUP-C', po_lines=1, asap=0, med='', p90=''),
        ]
        prior = {'asof': '2026-11-01', 'rows': [
            {'y': 'Grand Junction', 'c': 'TST-6', 'g': 'Fasteners', 's': 'SUP-OLD',
             'lm': 9, 'lp': 16, 'ln': 4, 'lb': 'Item from this supplier at this yard', 'uc': 2.25, 'lot': 25},
        ]}
        data = rb.rebuild_minmax_data([], dem, lt, prior_data=prior, today='2026-12-17')
        by_c = {r['c']: r for r in data['rows']}
        self.assertEqual((by_c['TST-1']['lm'], by_c['TST-1']['lp'], by_c['TST-1']['lb']), (1, 1, 'Item from this supplier at this yard'))
        self.assertEqual((by_c['TST-2']['lm'], by_c['TST-2']['lp'], by_c['TST-2']['lb']), (9, 13, 'Item, all yards'))
        self.assertEqual(by_c['TST-3']['lb'], 'Supplier at this yard')
        self.assertEqual((by_c['TST-4']['lm'], by_c['TST-4']['lp'], by_c['TST-4']['lb']), (5, 10, 'Item from this supplier at this yard (few POs)'))
        self.assertEqual(by_c['TST-5']['lb'], 'Supplier at this yard (few POs)')
        self.assertEqual((by_c['TST-6']['lm'], by_c['TST-6']['lp'], by_c['TST-6']['lb']), (9, 16, 'Earlier planner data (2026-11-01)'))
        self.assertEqual((by_c['TST-7']['lm'], by_c['TST-7']['lp'], by_c['TST-7']['lb']), (7, 14, 'Default 7 days (no PO history)'))

    def test_unit_cost_and_annualization_and_seasonality(self):
        gj_m = [10.0 if (k % 12) < 6 else 30.0 for k in range(24)]
        dur_m = [0.0] * 19 + [20.0] * 5
        dem = [
            _dem_row('19', 'TST-UC1', q52=100, cost=500, sales=10000, monthly=gj_m),
            _dem_row('19', 'TST-UC2', q52=100, cost=500, sales=1000, monthly=gj_m),
            _dem_row('19', 'TST-UC3', q52=100, cost=0, sales=1000, monthly=gj_m),
            _dem_row('17', 'TST-NEWY', q52=104, orders=10, sales=2000, cost=1000, monthly=dur_m),
        ]
        stock = [_stock_row('19', 'TST-UC1', avg_cost='7.25'), _stock_row('19', 'TST-UC2', avg_cost='0')]
        prior = {'asof': '2026-11-01', 'rows': [
            {'y': 'Grand Junction', 'c': 'TST-UC3', 'g': 'Other', 'lm': 7, 'lp': 14, 'ln': 0, 'lb': 'Default', 'uc': 3.5},
        ]}
        data = rb.rebuild_minmax_data(stock, dem, [], prior_data=prior, today='2026-12-17')
        by_c = {r['c']: r for r in data['rows']}
        self.assertEqual((by_c['TST-UC1']['uc'], by_c['TST-UC2']['uc'], by_c['TST-UC3']['uc']), (7.25, 5.0, 3.5))
        self.assertNotIn('Grand Junction', data['ann'])
        self.assertIn('Durango', data['ann'])
        self.assertEqual(by_c['TST-NEWY']['ann'], data['ann']['Durango']['k'])
        self.assertAlmostEqual(sum(data['seas']['_company']) / 12.0, 1.0, places=2)
        self.assertIn('Grand Junction|Other', data['seas'])
        self.assertNotIn('Durango|Other', data['seas'])

    def test_feeds_into_planner_minmax_and_staging_gating(self):
        staging = {
            '782': [{'night_id': 9, 'row_num': 1, 'data': _stock_row('19', 'TST-COMP', avg_cost='5.00')}],
            '785': [{'night_id': 9, 'row_num': 1, 'data': _dem_row('19', 'TST-COMP', q52=520, sd=4.0, orders=25, sales=5200, cost=2600)}],
            '786': [{'night_id': 9, 'row_num': 1, 'data': _lt_row('19', 'TST-COMP', sup='TST-SUP', po_lines=8, asap=6, med=8.0, p90=14.0, lot=20)}],
        }
        good_log = [{'night_id': 9, 'smartview_id': sv, 'status': 'pass', 'row_count': 1} for sv in (782, 785, 786)]
        data, rep = rb.rebuild_from_staging(staging, 9, good_log, today='2026-12-17')
        self.assertTrue(rep['ready'])
        rows = pm.compute(pm.page_with_data(data))
        pr = rows[('Grand Junction', 'TST-COMP')]
        self.assertTrue(pr.stock)
        self.assertGreater(pr.min, 0)
        self.assertGreaterEqual(pr.max, pr.min)
        self.assertEqual(pr.uc, 5.0)
        bad_log = good_log[:2] + [{'night_id': 9, 'smartview_id': 786, 'status': 'fail', 'row_count': 1}]
        data2, rep2 = rb.rebuild_from_staging(staging, 9, bad_log, today='2026-12-17')
        self.assertIsNone(data2)
        self.assertFalse(rep2['ready'])

    def test_sv782_785_786_metadata_migration_probe_and_history_merges(self):
        for sv in (782, 785, 786):
            self.assertFalse(smartviews.SMARTVIEWS[sv]['filters_confirmed'])
        with open(os.path.join(ROOT, 'supabase', 'migrations', '20261217000001_sv782_sv785_sv786.sql'), encoding='utf-8') as f:
            sql = f.read()
        for sv in (782, 785, 786):
            self.assertIn(f'create table public.bistrack_sv{sv}', sql)
            self.assertIn(f'alter table public.bistrack_sv{sv} enable row level security;', sql)
        self.assertIn('check (smartview_id in (782, 785, 786, 893, 894, 846, 847, 837, 866, 907, 908))', sql)
        self.assertNotIn('create or replace view public.latest_good_night', sql.lower())
        out = '\n'.join(probe.aggregates_rebuild_view(782, probe.EXPECTED_782, list(probe.EXPECTED_782),
                        [['19', 'TST-SECRET-ITEM', '10', '0', '5', '10', '9.99']]))
        self.assertIn('SV 782 expected headers: found=7/7 missing=none', out)
        self.assertNotIn('TST-SECRET-ITEM', out)
        with open(os.path.join(ROOT, 'rules', 'history_merges.csv'), newline='', encoding='utf-8') as f:
            self.assertEqual(len(list(csv.DictReader(f))), 118)


if __name__ == '__main__':
    unittest.main()
