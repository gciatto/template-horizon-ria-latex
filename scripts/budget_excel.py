#!/usr/bin/env python3
"""Read detailed Excel budgets and generate checked LaTeX without formula caches."""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
import json
import os
from pathlib import Path
import re
import sys

from admin_data import ROOT, PARTNER_NAME, read_manifest
from check_budget import INPUTS, EXTRA_INPUTS, MONEY, amount, rounded
from budget_workbook import (ACTIONS, PLACEHOLDERS, PURCHASE_SHARE, STAFF, address, funding_profile,
                             load, partners, resolve)


def number(cell, *, money=True, rate=False):
    value = cell.value
    if value is None or value == '':
        return None
    if cell.data_type == 'f':
        raise ValueError(f'{cell.parent.title}!{cell.coordinate}: enter a literal input number, not a formula')
    try:
        text = str(value)
        if money:
            return amount(text, rate=rate)
        if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', text):
            raise ValueError('expected finite nonnegative person-months or quantity')
        return Decimal(text)
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f'{cell.parent.title}!{cell.coordinate}: {error}') from error


def total(values):
    return sum((Decimal(value) for value in values), Decimal(0)) if all(value is not None for value in values) else None


def read_workbook(path, root=ROOT, funding='standard'):
    root = Path(root).resolve()
    path = Path(path)
    if not path.is_absolute():
        path = root / path
    book = load(path)
    sheets = partners(book)
    if funding_profile(book) != funding:
        raise ValueError('Workbook funding model (TOTAL!B2) must match FUNDING')
    manifest = {PARTNER_NAME.fullmatch(p.name).groups(): p for p in read_manifest(root)}
    rows, identities, wps, incomplete, notices = [], set(), None, [], []
    for sheet in sheets:
        name = sheet.title
        cell = lambda key: resolve(sheet, key)[0][0]
        identity = tuple(name.split('-', 1))
        if str(cell('participant').value or '').strip() != name:
            raise ValueError(f'{name}!{cell("participant").coordinate}: participant must read {name}')
        if identity not in manifest:
            raise ValueError(f'{name}: participant is not in part-a/partners/participants.tex')
        identities.add(identity)
        complete = str(cell('complete').value or '').lower()
        if complete not in ('', 'yes', 'no'):
            raise ValueError(f'{name}!{cell("complete").coordinate}: details complete must be yes, no or blank')
        if complete != 'yes':
            incomplete.append(f'{name}: detailed costs are not confirmed complete ({cell("complete").coordinate})')
        if sheet is sheets[0] and cell('action_type').value not in (None, '', *ACTIONS):
            raise ValueError(f'{name}!{cell("action_type").coordinate}: type of action must be one of {", ".join(ACTIONS)}')

        effort = {}
        for label, value in resolve(sheet, 'effort'):
            wp = label.value
            if wp in (None, ''):
                if value.value not in (None, ''):
                    raise ValueError(f'{name}!{value.coordinate}: person-months without a work package')
                continue
            if not isinstance(wp, str) or not re.fullmatch(r'WP[1-9][0-9]*', wp) or wp in effort:
                raise ValueError(f'{name}!{label.coordinate}: expected a unique WP identifier')
            pm = number(value, money=False)
            effort[wp] = None if pm is None else format(pm, 'f')
        if not effort or (wps is not None and wps != list(effort)):
            raise ValueError(f'{name}: work packages must match every partner sheet')
        wps = list(effort) if wps is None else wps

        def rows_of(key, inputs):
            """Rows with any entered input; fixed labels alone do not activate a row."""
            return [row for row in resolve(sheet, key)
                    if any(row[i].value not in (None, '') for i in inputs)]

        def described(row, cost, *required):
            if any(row[i].value in (None, '') or row[i].value in PLACEHOLDERS for i in required):
                incomplete.append(f'{name}: describe row {row[0].row} ({row[0].coordinate})')
                return None
            return cost

        staff_cost, staff_pm, costs = [], [], {}
        for key, *_ in STAFF:
            for row in rows_of(key, (0, 1, 2)):
                yearly, pm = number(row[1]), number(row[2], money=False)
                staff_pm.append(pm)
                staff_cost.append(described(row, None if None in (yearly, pm) else yearly * pm, 0))
        items = []
        for row in rows_of('subcontracts', (0, 1, 2)):
            items.append(described(row, number(row[2]), 0, 1))
        costs['subcontracting'] = items
        items = []
        for row in rows_of('equipment_items', range(6)):
            value, months, use, share = (number(row[2]), number(row[3], money=False),
                                         number(row[4], money=False), number(row[5], money=False))
            if months == 0 or (months is not None and months != months.to_integral_value()):
                raise ValueError(f'{name}!{row[3].coordinate}: depreciation months must be a positive whole number')
            if share is not None and share > 1:
                raise ValueError(f'{name}!{row[5].coordinate}: % use must be between 0% and 100%')
            cost = None if None in (value, months, use, share) else value * min(use, months) / months * share
            items.append(described(row, cost, 0))
        costs['equipment'] = items
        costs['other_goods'] = [described(row, number(row[1]), 0) for row in rows_of('other_items', (1,))]
        cfs = number(resolve(sheet, 'other_items')[0][1])
        items = []
        for row in rows_of('travel_items', (1, 2, 3)):
            trips, people, unit = number(row[1], money=False), number(row[2], money=False), number(row[3])
            for value, cell_ in ((trips, row[1]), (people, row[2])):
                if value is not None and value != value.to_integral_value():
                    raise ValueError(f'{name}!{cell_.coordinate}: enter a whole number')
            items.append(described(row, None if None in (trips, people, unit) else trips * people * unit, 0))
        costs['travel'] = items

        wp_pm = total(list(effort.values()))
        personnel_pm = total(staff_pm)
        if wp_pm is None:
            incomplete.append(f'{name}: missing effort; enter 0 explicitly for unused WPs')
        if wp_pm is not None and personnel_pm is not None and complete == 'yes' and wp_pm != personnel_pm:
            raise ValueError(f'{name}: staff effort {personnel_pm} differs from work-package effort {wp_pm}')
        budget = {}
        if complete == 'yes':
            for kind, key in (('subcontracting', 'subcontracting_eur'), ('travel', 'travel_subsistence_eur'),
                              ('equipment', 'equipment_eur'), ('other_goods', 'other_goods_works_services_eur')):
                value = total(costs[kind])
                if value is not None:
                    # As in the reference workbook, only the equipment total is rounded to whole euros.
                    budget[key] = format(whole(value) if kind == 'equipment' else rounded(value), '.2f')
            cost = total(staff_cost)
            if cost is not None and personnel_pm is not None and wp_pm is not None:
                average = (cost / 12 / personnel_pm).quantize(Decimal('0.000001'), ROUND_HALF_UP) \
                    .quantize(Decimal('0.01'), ROUND_CEILING) if personnel_pm else Decimal(0)
                budget['personnel_eur'] = format(whole(average * wp_pm), '.2f')
        rate = cell('funding_rate').value
        if rate not in (None, ''):
            if cell('funding_rate').data_type == 'f' or Decimal(str(rate)) not in {Decimal(str(v)) for v in ACTIONS.values()}:
                raise ValueError(f'{name}!{cell("funding_rate").coordinate}: choose the reimbursement rate from the list')
            budget['funding_rate_pct'] = format((Decimal(str(rate)) * 100).normalize(), 'f')
        for key, field in (('internally_invoiced', 'internally_invoiced_eur'),
                           ('financial_support', 'financial_support_eur'),
                           ('transnational_access', 'transnational_access_eur'),
                           ('virtual_access', 'virtual_access_eur'), ('pcp_ppi', 'pcp_ppi_eur'),
                           ('income_generated', 'income_generated_eur'),
                           ('financial_contributions', 'financial_contributions_eur'),
                           ('own_resources', 'own_resources_eur'), ('max_grant', 'max_grant_amount_eur'),
                           *((('indirect', 'indirect_eur'),) if funding == 'lump-sum' else ())):
            value = number(cell(key))
            if value is None and complete == 'yes' and field in ('internally_invoiced_eur', *EXTRA_INPUTS):
                value = Decimal(0)
            if value is not None:
                budget[field] = format(value, 'f')
        requested = cell('requested')
        # The reference workbook requests the maximum by default (=C18); any other value must be literal.
        requested_max = requested.data_type == 'f' and \
            requested.value.replace('$', '') == '=' + address(sheet, 'max_eu')
        if not requested_max:
            value = number(requested)
            if value is not None:
                budget['requested_eu_eur'] = format(value, 'f')
        personnel = Decimal(budget.get('personnel_eur', 'NaN'))
        purchases = total([budget.get(k) for k in ('travel_subsistence_eur', 'equipment_eur',
                                                   'other_goods_works_services_eur')])
        if purchases is not None and personnel.is_finite() and purchases > Decimal(str(PURCHASE_SHARE)) * personnel:
            notices.append(f'{name}: travel, equipment and other goods exceed 15% of personnel costs; '
                           'justify them in Part B table 3.1h')
        rows.append({'file': manifest[identity].relative_to(root).as_posix(),
                     'number': identity[0], 'acronym': identity[1], 'sheet': name,
                     'budget': budget, 'effort': effort, 'requested_max': requested_max, 'cfs': bool(cfs)})
    if identities != set(manifest):
        raise ValueError(f'Workbook partner sheets do not match manifest: missing {sorted(set(manifest) - identities)}')
    leaders = {}
    labels = {sheet.title: sheet.title.split('-', 1)[0] for sheet in sheets}
    if 'wp_leaders' in book.defined_names:
        from openpyxl.utils.cell import range_boundaries
        left, top, right, _ = range_boundaries(book.defined_names['wp_leaders'].attr_text.split('!')[1].replace('$', ''))
        effort_sheet = book['EFFORT']
        for column in range(left, right + 1):
            wp, leader = effort_sheet.cell(top, column).value, effort_sheet.cell(top + 1, column).value
            if leader in (None, ''):
                continue
            if wp not in (wps or []) or leader not in labels:
                raise ValueError(f'EFFORT!{effort_sheet.cell(top + 1, column).coordinate}: unknown WP or leader; run make budget-sync')
            leaders[wp] = labels[leader]
    for wp in wps or []:
        if wp not in leaders:
            incomplete.append(f'{wp}: work-package leader is not identified (EFFORT sheet)')
    return {'file': str(path), 'rows': rows, 'work_packages': wps or [],
            'leaders': leaders, 'incomplete': incomplete, 'notices': notices}


def whole(value):
    return value.quantize(Decimal(1), ROUND_HALF_UP)


def tex(value):
    escapes = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$',
               '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}'}
    return ''.join(escapes.get(char, char) for char in str(value))


def display(value, money=False):
    if value is None:
        return r'\HEPlaceholder{pending}'
    text = format(Decimal(value), '.2f' if money else 'f')
    return text.rstrip('0').rstrip('.') if not money and '.' in text else text


def cells(headers, rows, totals, *, money=False, bold=None, zeros=False):
    """Rendered header and body cells, including the total row.

    bold: (row, column) cells of work-package leaders; zeros: mark entered zeros.
    """
    head = [r'\textbf{' + tex(h) + '}' for h in headers]
    body = []
    for index, row in enumerate(rows):
        values = [tex(row[0])]
        for column, value in enumerate(row[1:]):
            rendered = display(value, money)
            if zeros and value is not None and Decimal(value) == 0:
                rendered = r'\HEZeroEffort{' + rendered + '}'
            values.append(r'\HELeaderEffort{' + rendered + '}' if bold and (index, column) in bold else rendered)
        body.append(values)
    body.append([r'\textbf{Total}', *(display(value, money) for value in totals)])
    return head, body


def table(headers, rows, totals, *, money=False, bold=None, zeros=False):
    """One split panel: 11bp type, repeated headers and page breaks."""
    count = len(headers) - 1
    width = (180 - 58 - 2 * (count + 1) * 2.2) / count
    columns = '|L{58mm}|' + (f'>{{\\raggedleft\\arraybackslash}}p{{{width - 0.8:.2f}mm}}|' * count)
    head, body = cells(headers, rows, totals, money=money, bold=bold, zeros=zeros)
    heading = r'\rowcolor{HETableGrey} ' + ' & '.join(head) + r' \\ \hline'
    lines = [r'\begingroup\setlength{\tabcolsep}{2.2mm}', r'\begin{longtable}{' + columns + '}',
             r'\hline', heading, r'\endfirsthead', r'\hline', heading, r'\endhead']
    lines.extend(' & '.join(values) + r' \\ \hline' for values in body)
    lines.extend([r'\end{longtable}', r'\endgroup', ''])
    return '\n'.join(lines)


def fitted(headers, rows, totals, panels, **style):
    """The whole table when it fits the line; otherwise the \\HEWideTables fallback."""
    head, body = cells(headers, rows, totals, **style)
    measure = [rf'\HEFitHead{{{column}}}{{{tex(word)}}}'
               for column, header in enumerate(headers, 1) for word in str(header).split()]
    measure += [rf'\HEFitCell{{{column}}}{{{value}}}' for values in body for column, value in enumerate(values, 1)]
    # The first column may wrap at spaces when that is what makes the table fit.
    measure += [rf'\HEFitMin{{\textbf{{{tex(word)}}}}}' for word in str(headers[0]).split()]
    measure += [rf'\HEFitMin{{{tex(word)}}}' for row in rows for word in str(row[0]).split()]
    measure.append(r'\HEFitMin{\textbf{Total}}')
    return '\n'.join([rf'\HEFitTable{{{len(headers)}}}{{%', *measure, '}{%',
                      ' & '.join(head) + r' \\ \hline', '}{%',
                      *(' & '.join(values) + r' \\ \hline' for values in body), '}{%',
                      *panels, '}', ''])


def write(path, text):
    """Replace a file only when its content changes (parallel builds share the directory;
    unchanged inputs do not retrigger editors that watch them)."""
    if not path.exists() or path.read_text(encoding='utf-8') != text:
        temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
        temporary.write_text(text, encoding='utf-8')
        temporary.replace(path)


def generate(root, workbook, directory, funding='standard'):
    from check_budget import check
    report = check(root, funding=funding, workbook=workbook)
    if report['errors']:
        raise ValueError('\n'.join(report['errors']))
    data = report['excel']
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    effective = [{**row['entered'], **row['calculated']} for row in report['rows']]
    fields = ['% Generated from Excel; do not edit.']
    for row, values in zip(data['rows'], effective):
        for key in (*MONEY, 'funding_rate_pct'):
            value = values.get(key, '')
            if value and key in MONEY:
                value = format(Decimal(value), '.2f')
            fields.append(r'\HEExcelBudgetField{' + row['number'] + '}{' + key + '}{' + value + '}')
    for wp in data['work_packages']:
        value = total([row['effort'][wp] for row in data['rows']])
        # Table 3.1a reads work-package totals; blank until every partner has entered them.
        fields.append(r'\HEExcelBudgetField{WP}{' + wp + '}{' + ('' if value is None else display(value)) + '}')
    write(directory / 'fields.tex', '\n'.join(fields) + '\n')
    budget = ['% Generated from Excel; do not edit.']
    groups = [(('personnel_eur', 'Personnel'), ('subcontracting_eur', 'Subcontracting'),
               ('travel_subsistence_eur', 'Travel')),
              (('equipment_eur', 'Equipment'), ('other_goods_works_services_eur', 'Other purchases'),
               ('internally_invoiced_eur', 'Internal invoices')),
              (('financial_support_eur', 'Third-party support'), ('transnational_access_eur', 'Transnational access'),
               ('virtual_access_eur', 'Virtual access'), ('pcp_ppi_eur', 'PCP/PPI')),
              (('indirect_eur', 'Indirect'), ('total_eligible_eur', 'Total eligible'), ('requested_eu_eur', 'Requested EU'))]
    def costs(keys):
        rows = [[row['number'] + ' / ' + row['acronym'], *(values.get(key) for key in keys)]
                for row, values in zip(data['rows'], effective)]
        return rows, [total([values.get(key) for values in effective]) for key in keys]
    panels = []
    for group in groups:
        keys, labels = zip(*group)
        panels.append(table(['Participant / EUR', *labels], *costs(keys), money=True))
    keys, labels = zip(*(item for group in groups for item in group))
    budget.append(fitted(['Participant / EUR', *labels], *costs(keys), panels, money=True))
    write(directory / 'overall-budget.tex', '\n'.join(budget))
    effort = ['% Generated from Excel; do not edit.']
    wps = data['work_packages']

    def effort_table(panel, render):
        rows, bold = [], set()
        for index, row in enumerate(data['rows']):
            rows.append([row['number'] + ' / ' + row['acronym'],
                         *(row['effort'][wp] for wp in panel), total(list(row['effort'].values()))])
            bold.update((index, column) for column, wp in enumerate(panel) if data['leaders'].get(wp) == row['number'])
        totals = [total([row['effort'][wp] for row in data['rows']]) for wp in panel]
        totals.append(total([total(list(row['effort'].values())) for row in data['rows']]))
        return render(['Participant', *panel, 'Total PM'], rows, totals, bold=bold, zeros=True)
    # Split fallback: four WP columns per panel keep table text at its required 11bp.
    panels = [effort_table(wps[start:start + 4], table) for start in range(0, len(wps), 4)]
    effort.append(effort_table(wps, lambda *args, **style: fitted(*args, panels, **style)))
    write(directory / 'staff-effort.tex', '\n'.join(effort))
    write(directory / 'checks.json', json.dumps(report, indent=2) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook', type=Path)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/excel-budget')
    parser.add_argument('--funding', choices=('standard', 'lump-sum'), default=os.environ.get('FUNDING') or 'standard')
    args = parser.parse_args()
    try:
        report = generate(args.root.resolve(), args.workbook, args.output, args.funding)
    except (OSError, ValueError, InvalidOperation) as error:
        print(f'Cannot generate Excel budget: {error}', file=sys.stderr)
        return 2
    print(f'Generated budget and effort for {len(report["rows"])} partner(s) in {args.output}')
    if report['incomplete']:
        print(f'Draft: {len(report["incomplete"])} incomplete item(s); see checks.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
