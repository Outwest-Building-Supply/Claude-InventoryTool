"""Tests for Max's follow-up reply of 2026-12-15 (his answers 1 to 8).

Each answer follows up one of the 22 questions, so its rows carry
decision_ref = "Max 2026-12-15 Qn" with that question's number:
1 -> Q2, 2 -> Q4, 3 -> Q5, 4 -> Q6, 5 and 6 -> Q18, 7 -> Q22, 8 -> Q18 (skip vs min/max).
The reply itself is not copied into the repo. Stdlib unittest only.
Run: python3 -m unittest discover -s tests -v
"""
import csv
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')
PENDING_DOC = os.path.join(ROOT, 'docs', 'pending-answers.md')
ALL5 = 'Glenwood Springs;Eagle;Grand Junction;Montrose;Durango'


def table(name):
    with open(os.path.join(RULES_DIR, name + '.csv'), newline='') as f:
        return list(csv.DictReader(f))


def by_id(name):
    return {r['rule_id']: r for r in table(name)}


def ref(q):
    return f'Max 2026-12-15 Q{q}'


class MaxReply1215Test(unittest.TestCase):

    def assertRow(self, name, rid, q, status, **values):
        r = by_id(name).get(rid)
        self.assertIsNotNone(r, f'{name} {rid} missing')
        self.assertEqual(r['status'], status, f'{name} {rid} status')
        self.assertEqual(r['decision_ref'], ref(q), f'{name} {rid} decision_ref')
        for k, v in values.items():
            self.assertEqual(r[k], v, f'{name} {rid} {k}')
        return r

    # ---- Answer 1 (Q2): pallet counts, GRID Product Data & Weights 5,000 lb tab
    def test_a1_ct_grid_pallet_counts(self):
        expected = {
            'QST6-13-20': (12, 30), 'QST8-13-20': (12, 30), 'QST10-13-20': (12, 30), 'QST12-13-20': (12, 30),
            'QST14-13-20': (12, 30), 'QST16-13-20': (12, 30), 'QSLC12-14-20': (12, 20),
            'DWS4-13-20': (48, 42), 'DWS6-13-20': (36, 32), 'DWS12-13-20': (16, 30),
            'WA14-14': (40, 25), 'WA14-9': (40, 25),
        }
        pallets = {'QST': 360, 'QSLC12-14-20': 240, 'DWS4-13-20': 2016, 'DWS6-13-20': 1152,
                   'DWS12-13-20': 480, 'WA14-14': 1000, 'WA14-9': 1000}
        rows = [r for r in table('pack_sizes') if r['decision_ref'] == ref(2)
                and r['applies_to'] == 'po' and r['match_type'] == 'code']
        got = {r['item']: r for r in rows}
        self.assertEqual(set(got), set(expected))
        for item, (pack, packs) in expected.items():
            r = got[item]
            want = pallets['QST'] if item.startswith('QST') else pallets[item]
            self.assertEqual(int(r['pack_qty']) * int(r['packs_per_pallet']), want, item)
            self.assertEqual((r['status'], r['pack_qty'], r['packs_per_pallet'], r['pallet_qty'], r['order_by']),
                             ('active', str(pack), str(packs), str(want), 'full_pallet'), item)
            self.assertEqual(bool(r['pending_on']), item.startswith('QST'), f'{item}: only QST is flagged')
        # The full-pallet pattern row is no longer waiting on counts.
        self.assertRow('pack_sizes', 'PK0189', 2, 'active', conflict_id='', pending_on='', order_by='full_pallet')
        # One active PO pallet row per code.
        po = [r['item'] for r in table('pack_sizes')
              if r['status'] == 'active' and r['applies_to'] == 'po' and r['pallet_qty'] and r['match_type'] == 'code']
        self.assertEqual(len(po), len(set(po)))

    # ---- Answer 2 (Q4): ToolPro $800 minimum = free freight, every yard
    def test_a2_toolpro_every_yard(self):
        self.assertRow('vendor_minimums', 'VM0032', 4, 'active', minimum='800', applies_to_yards=ALL5)
        self.assertRow('vendor_notes', 'VN0002', 4, 'active', note_type='free_freight_threshold', amount='800',
                       applies_to_yards=ALL5)
        self.assertRow('vendor_minimums', 'VM0025', 4, 'retired', conflict_id='', pending_on='')
        active = [r for r in table('vendor_minimums') if r['vendor'] == 'ToolPro' and r['status'] == 'active']
        self.assertEqual([r['rule_id'] for r in active], ['VM0032'])

    # ---- Answer 3 (Q5): Prime Source Montrose + Durango $750, $45 fuel, order cutoffs
    def test_a3_prime_source_montrose_durango(self):
        self.assertRow('vendor_minimums', 'VM0033', 5, 'active', minimum='750', applies_to_yards=ALL5)
        self.assertRow('vendor_minimums', 'VM0026', 5, 'retired', conflict_id='', pending_on='')
        self.assertRow('vendor_notes', 'VN0003', 5, 'active', amount='750', applies_to_yards=ALL5)
        fuel = self.assertRow('vendor_notes', 'VN0006', 5, 'active', note_type='fuel_surcharge', amount='45',
                              applies_to_yards='Montrose;Durango')
        self.assertTrue(fuel['pending_on'], 'fuel surcharge scope at the other yards is open')
        mon = self.assertRow('vendor_minimums', 'VM0029', 5, 'active', limit_type='order_day', applies_to_yards='Montrose')
        dur = self.assertRow('vendor_minimums', 'VM0030', 5, 'active', limit_type='order_day', applies_to_yards='Durango')
        self.assertEqual(mon['unit'], 'Friday by 3pm cutoff, Tuesday delivery')
        self.assertEqual(dur['unit'], 'Tuesday by 3pm cutoff, Thursday delivery')
        self.assertNotIn('Friday', dur['unit'])
        note = by_id('vendor_notes')['VN0003']['note']
        self.assertIn('Durango Tuesday 3pm for Thursday delivery', note)
        self.assertIn('Montrose Friday 3pm for Tuesday delivery', note)

    # ---- Answer 4 (Q6): Durango DWS4-13-20, DWS12-13-20 flagged, no suggestion, until 2027-02-08
    def test_a4_durango_ct_grid_flagged_until_feb8(self):
        for rid, item in (('SK0445', 'DWS4-13-20'), ('SK0446', 'DWS12-13-20')):
            r = self.assertRow('item_skips', rid, 6, 'active', yard='Durango', item=item, skip_type='hold',
                               skip_duration='one_time', expires_on='2027-02-08')
            self.assertTrue(r['pending_on'], f'{rid}: must be flagged')
        hb = self.assertRow('hub_items', 'HB0051', 6, 'active', hub_yard='Durango')
        for rid in ('SK0445', 'SK0446'):
            self.assertIn(rid, hb['pending_on'])
        # Everything else stays as BisTrack: no new min/max or skip rows for the other Durango CT grid codes.
        for item in ('BET154', 'DWS6-13-20', '1140CRF1'):
            self.assertFalse([r for r in table('item_skips') if r['yard'] == 'Durango' and r['item'] == item])
            self.assertFalse([r for r in table('minmax_overrides') if r['yard'] == 'Durango' and r['item'] == item])

    # ---- Answers 5 and 6 (Q18): one-time holds expired or held to 2027-03-01
    def test_a5_a6_hold_dates(self):
        expired = ['SK0054', 'SK0305', 'SK0306',                                   # answer 5
                   'SK0298', 'SK0299', 'SK0300', 'SK0301', 'SK0302', 'SK0303', 'SK0308']  # answer 6
        held = {'SK0304': 'DVTSCFT', 'SK0307': 'DVTSPF'}
        skips = by_id('item_skips')
        for rid in expired:
            self.assertRow('item_skips', rid, 18, 'active', skip_type='hold', skip_duration='one_time',
                           expires_on='2026-12-14', pending_on='')
        for rid, item in held.items():
            self.assertRow('item_skips', rid, 18, 'active', item=item, yard='Grand Junction', skip_type='hold',
                           skip_duration='one_time', expires_on='2027-03-01', pending_on='')
        self.assertEqual(skips['SK0054']['item'], 'LCI329')
        self.assertEqual(skips['SK0054']['yard'], 'Glenwood Springs')
        # Every Q18-era hold now has a date; no hold waits on an expiry. Holds re-tagged
        # from a skip on 2026-12-17 (Max, rule 4; SK0238) came with no date: flagged instead.
        for r in skips.values():
            if r['skip_type'] == 'hold' and r['status'] == 'active':
                if r['decision_ref'].startswith('Max 2026-12-17'):
                    self.assertTrue(r['pending_on'], r['rule_id'])
                else:
                    self.assertTrue(r['expires_on'], r['rule_id'])
        # DVTSPF: GJ min 180 is the active GJ hub default.
        mm = [r for r in table('minmax_overrides') if r['yard'] == 'Grand Junction' and r['item'] == 'DVTSPF'
              and r['status'] == 'active']
        self.assertEqual([(r['rule_id'], r['min_qty']) for r in mm], [('MM0654', '180')])

    # ---- Answer 7 (Q22): old notes
    def test_a7_notes_kept_and_archived(self):
        vn = self.assertRow('vendor_notes', 'VN0005', 22, 'active', note_type='vendor_part_number',
                            applies_to_yards='Eagle')
        self.assertIn('NS1', vn['note'])
        self.assertIn('GRL13', vn['note'])
        self.assertIn('Prime Source', vn['vendor'])
        jm = self.assertRow('vendor_notes', 'VN0007', 22, 'active', vendor='Johns Manville')
        self.assertTrue(jm['note'].startswith('CORBONDHFOW'))
        for rid, item in (('HB0036', 'ES120BR'), ('HB0043', 'SNS120W')):
            r = self.assertRow('hub_items', rid, 22, 'active', item=item, hub_yard='Glenwood Springs',
                               spoke_yards='Eagle', hub_role='rides_hub_order', source_ref='brand_yards.STI.codes')
            self.assertIn("Glenwood's on-order", r['notes'])
        notes = {r['rule_id']: r for r in table('notes_archive')}
        decided = {rid: r for rid, r in notes.items() if r['decision_ref'] == ref(22)}
        self.assertEqual(len(decided), 20)
        kept = {'NA0044': 'VN0005', 'NA0038': 'HB0036', 'NA0039': 'HB0043', 'NA0059': 'VN0007'}
        for rid, r in decided.items():
            # Archived, never deleted: every one stays a retired row with nothing pending.
            self.assertEqual((r['status'], r['pending_on']), ('retired', ''), rid)
            if rid in kept:
                self.assertEqual(r['same_item_rule_ids'], kept[rid], rid)
            else:
                self.assertIn('stays archived, no rule', r['notes'], rid)
        archived = [r['item'] for rid, r in decided.items() if rid not in kept]
        self.assertEqual(len(archived), 16)
        self.assertIn('58F8', archived)
        self.assertIn('National Gypsum', notes['NA0033']['notes'])
        self.assertEqual(len(notes), 85, 'no archived note is deleted')

    # ---- Answer 8 (Q18): GJ 58EXPTB8, 12EXPTB8 permanent 0/0 skips taken off
    def test_a8_gj_exp_tile_backer_skips_off(self):
        for rid, item in (('SK0254', '58EXPTB8'), ('SK0255', '12EXPTB8')):
            self.assertRow('item_skips', rid, 18, 'retired', yard='Grand Junction', item=item)
        live = [r['rule_id'] for r in table('item_skips') if r['yard'] == 'Grand Junction'
                and r['item'] in ('58EXPTB8', '12EXPTB8') and r['status'] == 'active']
        self.assertEqual(live, [])
        # No min/max override zeroes the reserve either (it is in BisTrack).
        mm = [r for r in table('minmax_overrides') if r['yard'] == 'Grand Junction'
              and r['item'] in ('58EXPTB8', '12EXPTB8') and r['status'] == 'active']
        self.assertEqual(mm, [])

    def test_reply_pending_items_listed(self):
        doc = open(PENDING_DOC).read()
        for rid, q in (('PK0233', 2), ('PK0238', 2), ('VN0006', 5), ('SK0445', 6), ('SK0446', 6), ('HB0051', 6)):
            self.assertRegex(doc, rf'(?m)^\| Q{q} \|.*{rid}', rid)
        # The Rule column (4th cell) of the pending table no longer lists the settled rows.
        rule_cells = ' '.join(re.split(r'(?<!\\)\|', line)[4] for line in doc.split('\n') if re.match(r'^\| Q\d+ \|', line))
        for rid in ('VM0025', 'VM0026', 'PK0189', 'SK0054', 'SK0304', 'SK0307', 'SK0254', 'SK0255'):
            self.assertNotIn(rid, rule_cells, f'{rid} is no longer pending')


if __name__ == '__main__':
    unittest.main()
