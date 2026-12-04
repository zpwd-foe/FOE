"""Workbook fidelity, coverage and interpretation-sensitive import checks."""
from pathlib import Path
import hashlib
import json
import re
import unittest

from import_workbook import DEFAULT_SOURCE, read_workbook, numeric

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / 'data/guide-data.json').read_text())
BUILDINGS = {b['sourceSheet']: b for b in DATA['buildings']}


class GuideDataTests(unittest.TestCase):
    def test_complete_source_coverage(self):
        self.assertEqual(len(BUILDINGS), 49)
        self.assertEqual(len({b['id'] for b in DATA['buildings']}), 49)
        self.assertEqual(sum(b['gold'] for b in BUILDINGS.values()), 21)
        self.assertEqual(sum(len(b['rows']) for b in BUILDINGS.values()), 123)
        self.assertEqual(sum(len(r['values']) for b in BUILDINGS.values() for r in b['rows']), 45300)
        for b in BUILDINGS.values():
            with self.subTest(building=b['name']):
                self.assertNotIn('screenshot', b)
                self.assertEqual(b['levels'], list(range(1, 501 if b['gold'] else 201)))
                self.assertEqual(len(b['levelData']), len(b['levels']))
                for row in b['rows']:
                    self.assertEqual(len(row['values']), len(b['levels']))
                    self.assertEqual(row['coverage'], sum(v is not None for v in row['values']))
                    self.assertIn(row['boost'], DATA['boosts'])
                    if row['tier'] == 'Gold':
                        self.assertEqual(row['values'][:100], [None] * 100)

    def test_latest_boosts_fill_old_gaps_without_inventing_missing_cells(self):
        copper, gold = BUILDINGS['SoZ']['rows']
        self.assertEqual(copper['values'][149], 304)
        self.assertEqual(gold['values'][149], 3)
        self.assertEqual(gold['coverage'], 400)
        self.assertEqual(gold['values'][223], 5)
        self.assertEqual(gold['values'][224], 5)
        self.assertEqual(gold['values'][499], 7)
        self.assertEqual(BUILDINGS['Colo']['rows'][2]['coverage'], 400)
        self.assertIsNotNone(BUILDINGS['ND']['rows'][0]['values'][110])
        self.assertEqual(BUILDINGS['BG']['rows'][0]['coverage'], 500)
        self.assertEqual(BUILDINGS['BG']['rows'][0]['values'][200], 75)
        self.assertEqual(BUILDINGS['SoZ']['levelData'][149][:2], [77623, 2235390])

    def test_unlock_costs_include_only_the_resources_named_in_each_sheet(self):
        for sheet, coins, supplies, goods in [('CENT', 4000000, None, 80), ('HYD', 5000000, None, 100),
                                              ('PEG', 3000000, None, 60), ('Cat', None, None, 150),
                                              ('SW', None, 4000000, 125)]:
            b = BUILDINGS[sheet]
            self.assertNotIn('pendingUnlockCosts', b)
            row = dict(zip(DATA['levelFields'], b['levelData'][10]))
            self.assertEqual((row['coins'], row['supplies'], row['goodsEach']), (coins, supplies, goods))

    def test_detail_costs_and_reward_error_are_traceable(self):
        shs = BUILDINGS['SHS']
        self.assertEqual(shs['levelData'][101][:7], [419150, 21797875, 1, 1, 8942400, 8942400, 25300])
        self.assertIn('400 levels', shs['costSource']['note'])
        self.assertIn('BP', shs['costSource']['blueprintNote'])
        cdm = BUILDINGS['CdM']
        self.assertEqual(cdm['costSource']['derivedReward'], {'cell':'N5', 'level':1, 'rank':2, 'value':4})
        self.assertEqual(cdm['levelData'][0][8], 4)

    def test_percent_units_and_charges(self):
        self.assertEqual(BUILDINGS['CF']['rows'][2]['values'][100], 5)
        aid = BUILDINGS['TT']['rows'][0]
        self.assertEqual(aid['unit'], 'count')
        self.assertEqual(aid['values'][0], 31)
        self.assertEqual(aid['values'][100], 192)
        blue = BUILDINGS['BG']['rows'][0]
        self.assertEqual(blue['values'][100], 65)
        self.assertEqual(blue['charges'][100], 13)
        self.assertEqual(BUILDINGS['BG']['rows'][1]['values'][0], 4159)
        self.assertEqual(BUILDINGS['ToR']['rows'][1]['values'][0], 3)
        self.assertEqual(BUILDINGS['FI']['rows'][1]['values'][0], 3)

    def test_shs_confirmed_multiplier_extension_has_explicit_provenance(self):
        row = next(row for row in BUILDINGS['SHS']['rows'] if row['boost'] == '58')
        self.assertEqual(row['values'][65:108], [4] * 43)
        self.assertEqual(row['coverage'], 500)
        self.assertEqual(row['values'][108], 4)
        self.assertEqual(row['values'][118], 5)
        confirmation, = row['source']['confirmedRanges']
        self.assertEqual((confirmation['fromLevel'], confirmation['toLevel'], confirmation['value']), (102, 108, 4))
        self.assertIn('User confirmed', confirmation['reason'])

    def test_icon_integrity_and_himeji_attack_scope(self):
        for info in DATA['boosts'].values():
            self.assertEqual(hashlib.sha256((ROOT / info['icon']).read_bytes()).hexdigest(), info['icon_sha256'])
        flagged = [b['name'] for b in BUILDINGS.values() if any(r.get('uncertain') for r in b['rows'])]
        self.assertEqual(flagged, [])
        himeji = next(row for row in BUILDINGS['HC']['rows'] if row['boost'] == '75')
        self.assertEqual(himeji['tier'], 'Gold')
        self.assertEqual(himeji['source']['column'], 'J')
        self.assertEqual(DATA['boosts']['75']['bonus_types'], ['defender_attack_boost'])
        self.assertEqual(DATA['boosts']['75']['scope'], 'GBG · defending army')
        self.assertEqual(DATA['boosts']['75']['label'], 'Attack multiplier')
        self.assertEqual(DATA['boosts']['75']['icon'], 'assets/icons/bonus_defending_attack_gbg_multiplier.png')
        self.assertEqual(BUILDINGS['HC']['notes'], [])
        self.assertTrue(any(row['boost'] == '63' for row in BUILDINGS['SV']['rows']))
        self.assertEqual(DATA['boosts']['63']['label'], 'Attack & defense multiplier')

    def test_fp_and_reward_boundaries(self):
        for b in BUILDINGS.values():
            total = 0
            for level, record in enumerate(b['levelData'], 1):
                self.assertEqual(len(record), len(DATA['levelFields']))
                total += record[0]
                self.assertEqual(total, record[1])
                self.assertTrue(all(value is None or value >= 0 for value in record))
                if not b['gold'] or level < 101:
                    self.assertEqual(record[12:14], [None, None])

    @unittest.skipUnless(DEFAULT_SOURCE.exists(), 'Raw authoring workbook is not required for deployment')
    def test_every_fp_resource_and_rank_matches_the_public_building_sheet(self):
        self.assertEqual(hashlib.sha256(DEFAULT_SOURCE.read_bytes()).hexdigest(), DATA['source']['sha256'])
        sheets = read_workbook(DEFAULT_SOURCE)
        for b in BUILDINGS.values():
            cells = sheets[b['sourceSheet']]
            headers = {v.lower(): k[:-1] for k,v in cells.items() if re.fullmatch(r'[A-Z]+4', k)}
            ranks = {v.lower(): k[:-1] for k,v in cells.items() if re.fullmatch(r'[A-Z]+3', k) and re.fullmatch(r'P[1-7]', v)}
            fields = {'fp': 'D', 'copperSets': headers['copper sets'], 'goldSets': headers.get('gold sets'),
                      'coins': headers.get('coins', headers.get('coins / supplies')),
                      'supplies': headers.get('supplies', headers.get('coins / supplies')),
                      'goodsEach': headers.get('goods (each)'), 'medals': headers.get('medals'), **ranks}
            for level, record in enumerate(b['levelData'], 1):
                for field, column in fields.items():
                    address = f'{column}{level+4}'
                    expected = 4 if (b['sourceSheet'], address, cells.get(address)) == ('CdM', 'N5', '#ERROR!') else numeric(cells, address)
                    self.assertEqual(record[DATA['levelFields'].index(field)], expected, (b['name'], level, field))


if __name__ == '__main__':
    unittest.main()
