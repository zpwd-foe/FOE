"""Read saved XLSX values without recalculating or altering the source workbook."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'data'))
from workbook_mapping import SHEETS, FIXED_ATTEMPT_SOURCES, DECISION_NOTES, CONFIRMED_BOOST_RANGES

PUBLIC_WORKBOOK = 'GB Update - PUBLIC.xlsx'
DEFAULT_SOURCE = ROOT.parent / 'input' / PUBLIC_WORKBOOK
if not DEFAULT_SOURCE.exists():
    DEFAULT_SOURCE = ROOT.parent / PUBLIC_WORKBOOK
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL_ID = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
# Keep P1–P7 and the pre-update cost columns at their existing offsets.
LEVEL_FIELDS = ['fp', 'totalFP', 'copperSets', 'goldSets', 'coins',
                'medals', 'goodsEach', 'p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7',
                'previousFP', 'previousTotalFP', 'supplies']


def read_workbook(path):
    with zipfile.ZipFile(path) as archive:
        strings = [''.join(node.itertext()) for node in ET.fromstring(archive.read('xl/sharedStrings.xml'))]
        targets = {node.get('Id'): node.get('Target') for node in ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))}
        sheets = {}
        for sheet in ET.fromstring(archive.read('xl/workbook.xml')).findall('m:sheets/m:sheet', NS):
            target = targets[sheet.get(REL_ID)]
            target = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
            cells = {}
            for cell in ET.fromstring(archive.read(target)).findall('m:sheetData/m:row/m:c', NS):
                value, inline = cell.find('m:v', NS), cell.find('m:is', NS)
                raw = value.text if value is not None else ''.join(inline.itertext()) if inline is not None else None
                if cell.get('t') == 's' and raw is not None:
                    raw = strings[int(raw)]
                if raw is not None:
                    if cell.get('t') == 'e':
                        raise ValueError(f"Workbook error: {sheet.get('name')}!{cell.get('r')} = {raw}")
                    cells[cell.get('r')] = raw
            sheets[sheet.get('name')] = cells
        return sheets


def column_index(column):
    result = 0
    for char in column:
        result = result * 26 + ord(char) - 64
    return result


def column_name(index):
    result = ''
    while index:
        index, digit = divmod(index - 1, 26)
        result = chr(65 + digit) + result
    return result


def numeric(cells, address, scale=1):
    value = cells.get(address)
    if value is None or value == '':
        return None
    number = Decimal(value) * scale
    if not number.is_finite():
        raise ValueError(f'Nonfinite value at {address}')
    return int(number) if number == number.to_integral_value() else float(number)


def base_rewards(total, level, gold):
    """Public workbook rank weights depend on level. Building tier limits the slots."""
    pool_percent = (25 if level < 10 else 30 if level < 40 else 40 if level < 70
                    else 25 if level <= 100 else 15 if level <= 200 else 10 if level <= 300
                    else 7 if level <= 400 else 5)
    weights = [120, 60, 20, 5, 1] if level <= 100 else [5040, 2520, 840, 210, 42, 7, 1]
    denominator = 100 * sum(weights)
    rounded = [(total * pool_percent * weight + denominator // 2) // denominator
               for weight in weights[:7 if gold else 5]]
    return [value + 1 if value in (1, 3) else value for value in rounded]


def apply_workbook(data, source=DEFAULT_SOURCE, sheets=None):
    source = Path(source)
    if sheets is None:
        sheets = read_workbook(source)
    costs = sheets['Costs']
    cost_columns = {value: column_index(re.sub(r'\d+', '', address))
                    for address, value in costs.items() if re.fullmatch(r'[A-Z]+2', address)}
    buildings = {b['order']: b for b in data['buildings']}
    for key, base, label in [('rare-relic', '91', 'Relic Hunt · rare relic'), ('rare-shard', '82', 'Mysterious Shards · rare reward')]:
        data['boosts'][key] = {**deepcopy(data['boosts'][base]), 'id': key, 'label': label,
            'description': 'This rare-reward percentage is separate from the overall trigger chance. It is not combined with that chance here.', 'mechanic': 'Chance'}
    data['boosts']['82']['description'] = 'A chance to create a hidden shard reward in an active cultural settlement. The rare-reward percentage is shown separately.'
    data['boosts']['91']['description'] = 'A chance to create a relic after completing a GE encounter. The rare-relic percentage is shown separately.'
    data['boosts']['19']['description'] = 'A chance of a better reward when you aid another player. Reward value depends on the reward received.'
    data['boosts']['97']['description'] = 'A chance of an enhanced reward after eligible main-city victories, up to the listed battle limit.'
    for sheet_name, (order, specs) in SHEETS.items():
        cells, building = sheets[sheet_name], buildings[order]
        levels = sorted(int(Decimal(value)) for address, value in cells.items()
                        if re.fullmatch(r'C\d+', address) and re.fullmatch(r'\d+(?:\.0)?', value))
        expected_max = 500 if building['gold'] else 200
        assert levels == list(range(1, expected_max + 1)), sheet_name
        assert all(numeric(cells, f'C{level+4}') == level for level in levels), sheet_name
        existing = {r['boost']: r for r in building['rows']}
        rows = []
        for index, (key, column, scale, *attempts) in enumerate(specs):
            tier = existing.get(key, {}).get('tier', 'Copper')
            values = [None if tier == 'Gold' and level < 101 else numeric(cells, f'{column}{level+4}', scale) for level in levels]
            confirmations = CONFIRMED_BOOST_RANGES.get((sheet_name, key), [])
            for confirmation in confirmations:
                for level in range(confirmation['fromLevel'], confirmation['toLevel'] + 1):
                    values[level - 1] = confirmation['value']
            unit = 'count' if key == '2' else 'percent' if scale == 100 or key == '5' else 'levels' if key in ('21', '92') else 'count'
            row = {'id': f'{order:02d}-{index+1}', 'boost': key, 'tier': tier, 'unit': unit,
                   'values': values, 'source': {'sheet': sheet_name, 'column': column, 'scale': scale},
                   'coverage': sum(value is not None for value in values)}
            if confirmations:
                row['source']['confirmedRanges'] = deepcopy(confirmations)
            if existing.get(key, {}).get('uncertain'):
                row['uncertain'] = True
            if attempts:
                attempt = attempts[0]
                row['charges'] = [None if tier == 'Gold' and level < 101 else numeric(cells, f'{attempt}{level+4}') if isinstance(attempt, str) else attempt if values[level-1] is not None else None for level in levels]
                row['source']['charges'] = attempt if isinstance(attempt, str) else f"Main (New)!{FIXED_ATTEMPT_SOURCES[sheet_name]}"
            rows.append(row)
        headers = {value.casefold(): address[:-1] for address, value in cells.items() if re.fullmatch(r'[A-Z]+4', address)}
        cost_base = cost_columns[cells['A1']]
        cost_source = {'sheet': sheet_name, 'column': 'D', 'comparisonSheet': 'Costs',
                       'postColumn': column_name(cost_base+2)}
        resource_columns = [headers.get('copper sets'), headers.get('gold sets'),
                            headers.get('coins / supplies', headers.get('coins')), headers.get('medals'),
                            headers.get('goods (each)'), headers.get('coins / supplies', headers.get('supplies'))]
        rank_columns = {value: address[:-1] for address, value in cells.items()
                        if re.fullmatch(r'[A-Z]+3', address) and re.fullmatch(r'P[1-7]', value)}
        assert set(rank_columns) == {f'P{i}' for i in range(1, 8 if building['gold'] else 6)}, sheet_name
        level_data, disagreements, running_total = [], [], 0
        for level in levels:
            row_number = level + 4
            fp = numeric(cells, f'D{row_number}')
            if not isinstance(fp, int) or fp < 0:
                raise ValueError(f'{sheet_name}!D{row_number}: invalid level cost')
            running_total += fp
            summary_fp = numeric(costs, f'{column_name(cost_base+2)}{row_number}')
            summary_total = numeric(costs, f'{column_name(cost_base+3)}{row_number}')
            if (fp, running_total) != (summary_fp, summary_total):
                if sheet_name != 'SHS':
                    raise ValueError(f'{sheet_name}, level {level}: detail and Costs disagree')
                disagreements.append(level)
            resources = [numeric(cells, f'{column}{row_number}') if column else None for column in resource_columns]
            rewards = base_rewards(fp, level, building['gold'] and level >= 101)
            for rank, expected in enumerate(rewards, 1):
                address = f'{rank_columns[f"P{rank}"]}{row_number}'
                if (sheet_name, address, cells.get(address)) == ('CdM', 'N5', '#ERROR!'):
                    cost_source['derivedReward'] = {'cell': address, 'level': level, 'rank': rank, 'value': expected}
                elif numeric(cells, address) != expected:
                    raise ValueError(f'{sheet_name}!{address}: saved reward differs from the workbook rank formula')
            rewards += [None] * (7 - len(rewards))
            level_data.append([fp, running_total, *resources[:5], *rewards,
                               numeric(costs, f'{column_name(cost_base)}{row_number}'),
                               numeric(costs, f'{column_name(cost_base+1)}{row_number}'), resources[5]])
        if disagreements:
            cost_source['note'] = (f'FP costs use the {sheet_name} building sheet. The Costs summary disagrees '
                                   f'at {len(disagreements)} levels, starting at level {disagreements[0]}.')
        if sheet_name == 'SHS' and cells.get('D1'):
            cost_source['blueprintNote'] = cells['D1']
        building.update({'levels': levels, 'rows': rows, 'levelData': level_data,
                         'sourceSheet': sheet_name, 'guidance': DECISION_NOTES[order],
                         'costSource': cost_source,
                         'notes': [], 'workbookNotes': []})
        building.pop('pendingUnlockCosts', None)
        if sheet_name == 'TT':
            building['workbookNotes'].append('Aid Goods uses the displayed numbers from the percentage-formatted detail column as counts, consistent with the workbook overview (Main (New)!D83).')
        if sheet_name == 'CF':
            building['workbookNotes'].append('Heroic Tavern percentages are stored as whole percentages in this sheet; they are not multiplied by 100.')
        for address in {'SV': ['G2'], 'HC': ['H2', 'I2']}.get(sheet_name, []):
            if cells.get(address):
                building['workbookNotes'].append(f'Reward notes in {sheet_name}!{address}: {cells[address].replace(chr(10), "; ")}. No individual reward probabilities are supplied.')
        for key in ['screenshot', 'screenshotSha256', 'sourceImage']:
            building.pop(key, None)
    data.update({'schemaVersion': 3, 'levelFields': LEVEL_FIELDS,
        'source': {'name': source.name, 'author': 'Ubernerd', 'sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                   'method': 'Saved building detail sheets supply per-level costs, resources and boosts. Base contributor FP follows the workbook formulas and is checked against each saved reward.', 'sheetCount': len(sheets)},
        'methodology': {
            'values': 'Boosts use the per-building detail sheets. Percent fractions are converted to displayed percentages.',
            'costs': 'Upgrade FP sums the building detail costs after the current level through the target. Cumulative FP is calculated from those costs. The Costs sheet supplies the pre-update comparison. A combined Coins / Supplies column charges that amount of each resource. Separate resource columns charge only the named resource.',
            'rewards': 'Reward pools are 25% at levels 1–9, 30% at 10–39, 40% at 40–69, 25% at 70–100, 15% at 101–200, 10% at 201–300, 7% at 301–400 and 5% at 401–500. Levels through 100 use five rank weights. From 101 all buildings use seven rank weights, with only the first five payable on Copper-only buildings. After rounding each base reward to whole FP, 1 becomes 2 and 3 becomes 4. CdM!N5 is calculated from the same rule when its saved formula reports an error.',
            'icons': 'Dashboard boost names, icons and army terminology follow the tracker pairings, with reviewed building-specific scope corrections. Himeji Castle Gold uses the user-confirmed blue attack multiplier in GBG.',
            'recommendations': 'Play-style guidance is editorial; ratings are not calculated cost, efficiency or payback rankings.',
            'gaps': 'Gold unlocks at 101. Costs and rewards cover levels 1–500 for Gold buildings and 1–200 for Copper-only buildings.'}})
    data.pop('sourceArticle', None)
    return data
