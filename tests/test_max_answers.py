"""Tests for the rule data that encodes Max's answers of 2026-12-14 (Q1 to Q22).

Each test reads rules/*.csv and checks the answer is in the tables exactly as
decided, with provenance (decision_ref = "Max 2026-12-14 Qn"), and that every
pending item is flagged in the data and listed in docs/pending-answers.md.
Stdlib unittest only. Run: python3 -m unittest discover -s tests -v
"""
import csv
import glob
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')
PENDING_DOC = os.path.join(ROOT, 'docs', 'pending-answers.md')
BUYERS = os.path.join(ROOT, 'original', 'buyers.json')


def read(path):
    with open(path) as f:
        return f.read()


def table(name):
    with open(os.path.join(RULES_DIR, name + '.csv'), newline='') as f:
        return list(csv.DictReader(f))


def by_id(name):
    return {r['rule_id']: r for r in table(name)}


def ref(q):
    return f'Max 2026-12-14 Q{q}'


class MaxAnswersTest(unittest.TestCase):

    def assertRow(self, name, rid, q, status, **values):
        r = by_id(name).get(rid)
        self.assertIsNotNone(r, f'{name} {rid} missing')
        self.assertEqual(r['status'], status, f'{name} {rid} status')
        self.assertEqual(r['decision_ref'], ref(q), f'{name} {rid} decision_ref')
        for k, v in values.items():
            self.assertEqual(r[k], v, f'{name} {rid} {k}')
        return r

    def active_minmax(self, yard, item):
        return [r for r in table('minmax_overrides')
                if r['yard'] == yard and r['item'] == item and r['status'] == 'active']

    def test_no_open_questions_left(self):
        for path in glob.glob(os.path.join(RULES_DIR, '*.csv')):
            with open(path, newline='') as f:
                left = [r['rule_id'] for r in csv.DictReader(f) if r['status'] == 'open_question']
            self.assertEqual(left, [], os.path.basename(path))

    def test_every_question_has_a_decision_row(self):
        # Each question has a row decided on 12/14 or by Max's 12/15 follow-up on it.
        seen = set()
        for path in glob.glob(os.path.join(RULES_DIR, '*.csv')):
            with open(path, newline='') as f:
                for r in csv.DictReader(f):
                    m = re.match(r'^Max 2026-12-1[45] (Q\d+)$', r['decision_ref'])
                    if m:
                        seen.add(m.group(1))
        self.assertEqual({f'Q{q}' for q in range(1, 23)} - seen, set())

    def test_q1_ct_tile_one_rule(self):
        self.assertRow('vendor_minimums', 'VM0006', 1, 'active', minimum='4')
        self.assertIn('80 cartons', by_id('vendor_minimums')['VM0006']['unit'])
        self.assertRow('vendor_minimums', 'VM0005', 1, 'retired')
        active = [r for r in table('vendor_minimums') if r['vendor'] == 'CertainTeed ACT tile' and r['status'] == 'active']
        self.assertEqual([r['rule_id'] for r in active], ['VM0006'])

    def test_q2_ct_pallet_sizes(self):
        self.assertRow('pack_sizes', 'PK0190', 2, 'active', pack_unit='carton', pallet_qty='20')
        for rid, item, pallet, packs in (('PK0230', 'EZCS4-12-12', '3600', '60'),
                                         ('PK0231', 'EZCS2-12-12', '3600', '60'),
                                         ('PK0232', 'EZCS12-12-15', '600', '30')):
            self.assertRow('pack_sizes', rid, 2, 'active', item=item, pallet_qty=pallet,
                           packs_per_pallet=packs, order_by='full_pallet')
        # PK0189 (the other CT grid counts) was answered on 12/15: tests/test_max_reply_1215.py.

    def test_q3_sti_is_prepaid_freight_not_a_minimum(self):
        sti = [r for r in table('vendor_minimums') if 'STI' in r['vendor'] or 'Specified' in r['vendor']]
        self.assertEqual(sti, [], 'STI must not be in vendor_minimums')
        r = self.assertRow('vendor_notes', 'VN0001', 3, 'active', note_type='prepaid_freight_threshold', amount='5000')
        self.assertIn('VM0012', r['notes'])
        self.assertIn('VM0013', r['notes'])

    def test_q4_toolpro_glenwood(self):
        # 12/14: $800 at Glenwood. Extended to every yard on 12/15 (tests/test_max_reply_1215.py).
        r = by_id('vendor_minimums')['VM0032']
        self.assertEqual((r['status'], r['minimum'], r['vendor']), ('active', '800', 'ToolPro'))
        self.assertIn('Glenwood Springs', r['applies_to_yards'].split(';'))
        n = by_id('vendor_notes')['VN0002']
        self.assertEqual((n['status'], n['note_type'], n['amount']), ('active', 'free_freight_threshold', '800'))

    def test_q5_prime_source_per_yard(self):
        # 12/14: $750 per yard at Glenwood, Eagle, GJ. Montrose and Durango added on 12/15.
        r = by_id('vendor_minimums')['VM0033']
        self.assertEqual((r['status'], r['minimum']), ('active', '750'))
        self.assertIn('per yard', r['unit'])
        for yard in ('Glenwood Springs', 'Eagle', 'Grand Junction'):
            self.assertIn(yard, r['applies_to_yards'].split(';'))

    def test_q6_ct_grid_durango_by_transfer(self):
        self.assertRow('hub_items', 'HB0050', 6, 'active', hub_yard='Montrose', hub_role='transfer_source')
        r = by_id('hub_items')['HB0051']
        self.assertEqual((r['status'], r['hub_yard']), ('active', 'Durango'))
        self.assertTrue(r['pending_on'])

    def test_q7_glenwood_not_a_carton_hub(self):
        self.assertRow('hub_items', 'HB0106', 7, 'active', hub_yard='Glenwood Springs', hub_role='not_hub')

    def test_q8_hub_sheet_contents(self):
        self.assertRow('email_routing', 'ER0072', 8, 'active', category_or_vendor='USG ACT and grid; GJ hub transfers')
        self.assertRow('email_routing', 'ER0073', 8, 'retired')
        self.assertRow('email_routing', 'ER0074', 8, 'active')
        r = self.assertRow('email_routing', 'ER0102', 8, 'active', condition='never on this sheet')
        for word in ('Lag Driver', 'steel', 'Plaster Weld', 'NoCoat'):
            self.assertIn(word, r['category_or_vendor'])

    def test_q9_q10_cc(self):
        self.assertRow('email_routing', 'ER0076', 9, 'retired')
        self.assertRow('email_routing', 'ER0103', 9, 'active', cc_people='Billy;James;Edwin;Josh;Hugh')
        self.assertRow('email_routing', 'ER0082', 10, 'retired')
        self.assertRow('email_routing', 'ER0104', 10, 'active', yard='Montrose', cc_people='Misty')
        self.assertIn('Jordan', by_id('email_routing')['ER0086']['cc_people'])
        people = {r['person'] for r in table('people') if r['status'] == 'active'}
        for rid in ('ER0103', 'ER0104'):
            for p in by_id('email_routing')[rid]['cc_people'].split(';'):
                self.assertIn(p, people, f'{rid}: {p} not in people.csv')

    def test_q11_container_cadence(self):
        self.assertRow('vendor_minimums', 'VM0034', 11, 'active', limit_type='order_cadence', minimum='6')

    def test_q12_eagle_steel_never_blank(self):
        active = [r for r in table('supplier_overrides')
                  if r['yard'] == 'Eagle' and r['item'] == 'stock steel' and r['status'] == 'active']
        self.assertEqual(len(active), 1)
        self.assertTrue(active[0]['supplier'].startswith('CLARKDIETRICH'))
        self.assertTrue(active[0]['pending_on'])
        self.assertRow('supplier_overrides', 'SU0161', 12, 'retired')

    def test_q13_to_q17_minmax(self):
        expected = {
            ('Grand Junction', '2310'): ('80', '160', 13),
            ('Montrose', 'CCW-410'): ('6', '50', 14),
            ('Glenwood Springs', 'DVTSP'): ('31', '48', 15),
            ('Grand Junction', '3210'): ('0', '0', 16),
            ('Glenwood Springs', 'W3'): ('1000', '2000', 17),
        }
        for (yard, item), (mn, mx, q) in expected.items():
            rows = self.active_minmax(yard, item)
            self.assertEqual(len(rows), 1, f'{yard} {item}: exactly one active min/max')
            self.assertEqual((rows[0]['min_qty'], rows[0]['max_qty'], rows[0]['decision_ref']), (mn, mx, ref(q)))
        for rid, q in (('MM0640', 13), ('MM0122', 14), ('MM0240', 15), ('MM0437', 16)):
            self.assertRow('minmax_overrides', rid, q, 'retired')
        self.assertIn('9/13', by_id('minmax_overrides')['MM0679']['pending_on'])

    def test_q18_skip_vs_minmax(self):
        skips = by_id('item_skips')
        for rid, mm in (('SK0016', 'MM0578'), ('SK0030', 'MM0585'), ('SK0093', 'MM0245')):
            self.assertRow('item_skips', rid, 18, 'active', skip_duration='permanent')
            self.assertRow('minmax_overrides', mm, 18, 'retired')
        for rid, mm in (('SK0054', 'MM0299'), ('SK0304', 'MM0448'), ('SK0305', 'MM0444'), ('SK0306', 'MM0549')):
            # One-time holds; their expiry dates came on 12/15 (tests/test_max_reply_1215.py).
            self.assertEqual((skips[rid]['status'], skips[rid]['skip_duration']), ('active', 'one_time'), rid)
            self.assertRow('minmax_overrides', mm, 18, 'active')
        for r in skips.values():
            self.assertIn(r['skip_duration'], ('', 'permanent', 'one_time'), r['rule_id'])
            if r['skip_type'] == 'hold':
                # Every hold is one-time (Q18; the 8 unnamed GJ holds confirmed on 12/15).
                self.assertEqual(r['skip_duration'], 'one_time', r['rule_id'])
            if r['skip_duration'] == 'one_time' and not r['expires_on']:
                self.assertTrue(r['pending_on'], f'{r["rule_id"]}: undated hold must be flagged')

    def test_q19_gj_hub_defaults_active(self):
        mm = by_id('minmax_overrides')
        for n in range(646, 665):
            r = mm[f'MM0{n}']
            self.assertEqual((r['status'], r['decision_ref']), ('active', ref(19)), r['rule_id'])
        self.assertEqual((mm['MM0646']['item'], mm['MM0646']['min_qty'], mm['MM0646']['max_qty']), ('DF', '350', '700'))

    def test_q20_pack_worksheet_reference_only(self):
        rows = [r for r in table('pack_sizes') if r['decision_ref'] == ref(20)]
        self.assertEqual(len(rows), 39)
        for r in rows:
            self.assertEqual(r['applies_to'], 'reference', r['rule_id'])

    def test_q21_wind_lock_is_a_vendor_note(self):
        self.assertFalse([r for r in table('item_skips') if 'Essential 5' in r['item']])
        r = self.assertRow('vendor_notes', 'VN0004', 21, 'active', vendor='Wind-Lock', note_type='program_note')
        self.assertIn('SK0444', r['notes'])

    def test_q22_notes_archived_not_deleted(self):
        keys = list(json.loads(read(BUYERS))['notes'])
        rows = table('notes_archive')
        self.assertEqual([r['note_key'] for r in rows], keys, 'every buyers.json note archived, in order')
        for r in rows:
            # The 20 notes with no same-item rule were decided by Max on 12/15 (no longer pending).
            self.assertEqual(r['status'], 'retired', r['rule_id'])
            self.assertIn(r['decision_ref'], (ref(22), 'Max 2026-12-15 Q22'), r['rule_id'])
            if r['decision_ref'] == ref(22):
                self.assertTrue(r['pending_on'], r['rule_id'])
            if r['note_date']:
                self.assertLessEqual(r['note_date'], '2026-12-08', r['rule_id'])
        # Codes and dates only: the note text itself is not copied.
        notes = json.loads(read(BUYERS))['notes']
        blob = read(os.path.join(RULES_DIR, 'notes_archive.csv'))
        for text in notes.values():
            if isinstance(text, str) and len(text) > 40:
                self.assertNotIn(text[:40], blob)

    def test_one_active_minmax_per_yard_item(self):
        seen = {}
        for r in table('minmax_overrides'):
            if r['status'] == 'active':
                key = (r['yard'], r['item'])
                self.assertNotIn(key, seen, f'{key}: {seen.get(key)} and {r["rule_id"]} both active')
                seen[key] = r['rule_id']

    def test_pending_items_listed_without_names(self):
        doc = read(PENDING_DOC)
        for path in glob.glob(os.path.join(RULES_DIR, '*.csv')):
            name = os.path.basename(path)[:-4]
            if name in ('rule_inventory', 'notes_archive'):
                continue
            with open(path, newline='') as f:
                for r in csv.DictReader(f):
                    if r['pending_on'] or r['status'] == 'pending':
                        self.assertIn(r['rule_id'], doc, f'{name} {r["rule_id"]} pending but not in pending-answers.md')
                        q = r['decision_ref'].rsplit(' ', 1)[-1]
                        self.assertRegex(doc, rf'(?m)^\| {q} \|.*{r["rule_id"]}', f'{r["rule_id"]} not listed under {q}')
        for r in table('notes_archive'):
            if r['pending_on'].startswith('no active rule'):
                self.assertIn(r['item'], doc, f'archived note {r["note_key"]} with no rule not listed')
        for p in table('people'):
            for n in filter(None, (p['person'], p['full_name'])):
                self.assertIsNone(re.search(rf'\b{re.escape(n)}\b', doc), f'name {n} in pending-answers.md')


if __name__ == '__main__':
    unittest.main()
