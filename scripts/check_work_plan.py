#!/usr/bin/env python3
"""Check the work plan for consistency, and its participation against budget effort.

Draft mode fails on contradictions; missing information is reported and fails
only with --strict. The effort cross-check runs per entity (a partner, or the
members of a group summed) when an Excel budget is in use.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sys

from admin_data import ROOT
import work_plan

TYPES = ('R', 'DEM', 'DEC', 'DATA', 'DMP', 'ETHICS', 'SECURITY', 'OTHER')
LEVELS = ('PU', 'SEN', 'R-UE/EU-R', 'C-UE/EU-C', 'S-UE/EU-S')
RATINGS = ('Low', 'Medium', 'High')  # risk likelihood and severity (table 3.1e)
EARLY = 6  # DMP and dissemination/exploitation plan, per the table 3.1c guidance


def check(root=ROOT, strict=False, funding='standard', workbook=None):
    root = Path(root).resolve()
    plan = work_plan.read(root)
    errors, warnings, incomplete, notices = list(plan['issues']), [], [], []
    duration = plan['project']['duration']
    names, entity = work_plan.entities(plan)
    numbers = {p['acronym']: p['number'] for p in plan['participants']}
    tasks = {t['id']: t for wp in plan['work_packages'] for t in wp['tasks']}

    def need(item, key, what=None):
        if item.get(key) in (None, '', []):
            incomplete.append(f'{item["where"]}: {item["id"]} {what or key} is missing')

    def known(item, name, role):
        if name and name not in names:
            errors.append(f'{item["where"]}: {item["id"]} {role} {name!r} is neither a Part A short name nor a group')

    def months_ok(item, value, what):
        if duration and not 1 <= value <= duration:
            errors.append(f'{item["where"]}: {item["id"]} {what} {value} is outside months 1-{duration}')

    def members(listed):
        return {a for name in listed for a in names.get(name, ())}

    for name, listed in plan['groups'].items():
        if name in numbers:
            errors.append(f'Group {name} reuses a participant short name')
        for member in listed:
            if member not in numbers:
                errors.append(f'Group {name}: {member!r} is not a Part A short name')

    involved_anywhere = set()
    for wp in plan['work_packages']:
        for key in ('title', 'lead', 'objectives'):
            need(wp, key)
        known(wp, wp['lead'], 'leader')
        if not wp['tasks']:
            incomplete.append(f'{wp["where"]}: {wp["id"]} has no tasks')
        task_members = set()
        for task in wp['tasks']:
            for key in ('title', 'lead', 'months', 'description'):
                need(task, key)
            for name in task['participants']:
                known(task, name, 'participant')
            task_members |= members(task['participants'])
            previous = None
            for start, end in sorted(task['months']):
                if end < start:
                    errors.append(f'{task["where"]}: {task["id"]} period {start}-{end} ends before it starts')
                if previous is not None and start <= previous:
                    errors.append(f'{task["where"]}: {task["id"]} periods overlap')
                previous = end
                months_ok(task, start, 'start month')
                months_ok(task, end, 'end month')
            start = min((s for s, _ in task['months']), default=None)
            for other in task['after']:
                before = min((s for s, _ in tasks[other]['months']), default=None)
                if start is not None and before is not None and start < before:
                    warnings.append(f'{task["where"]}: {task["id"]} starts in month {start}, '
                                    f'before {other} (month {before}) on which it depends')
        involved_anywhere |= task_members
        if wp['lead'] in names and wp['tasks'] and not names[wp['lead']] & task_members:
            warnings.append(f'{wp["where"]}: {wp["id"]} leader {wp["lead"]} takes part in none of its tasks')
        own = {t['id'] for t in wp['tasks']}
        for item in wp['deliverables']:
            for key in ('title', 'description', 'lead', 'type', 'dissemination', 'month', 'tasks'):
                need(item, key)
            known(item, item['lead'], 'leader')
            if item['type'] and item['type'] not in TYPES:
                errors.append(f'{item["where"]}: {item["id"]} type {item["type"]!r} is not one of {", ".join(TYPES)}')
            if item['dissemination'] and item['dissemination'] not in LEVELS:
                errors.append(f'{item["where"]}: {item["id"]} dissemination {item["dissemination"]!r} '
                              f'is not one of {", ".join(LEVELS)}')
            if item['month'] is not None:
                months_ok(item, item['month'], 'delivery month')
            for update in item['updates']:
                months_ok(item, update, 'update month')
            if item['updates'] != sorted(set(item['updates'])) or \
                    (item['month'] is not None and item['updates'] and item['updates'][0] <= item['month']):
                errors.append(f'{item["where"]}: {item["id"]} updates must be distinct months after delivery, in order')
            foreign = sorted(set(item['tasks']) - own)
            if foreign:
                warnings.append(f'{item["where"]}: {item["id"]} is produced by tasks of another work package: '
                                f'{", ".join(foreign)}')
            segments = [s for t in item['tasks'] for s in tasks[t]['months']]
            if item['month'] is not None and segments and not \
                    min(s for s, _ in segments) <= item['month'] <= max(e for _, e in segments):
                warnings.append(f'{item["where"]}: {item["id"]} is due in month {item["month"]}, '
                                f'outside its producing tasks')
            producers = members(n for t in item['tasks'] for n in tasks[t]['participants'])
            if item['lead'] in names and producers and not names[item['lead']] & producers:
                warnings.append(f'{item["where"]}: {item["id"]} leader {item["lead"]} takes part in none of its tasks')

    spans = {wp['id']: wp['start'] for wp in plan['work_packages']}
    for item in plan['milestones']:
        for key in ('title', 'wps', 'month', 'verification'):
            need(item, key, 'means of verification' if key == 'verification' else None)
        if item['month'] is not None:
            months_ok(item, item['month'], 'due month')
            starts = [spans[wp] for wp in item['wps'] if spans.get(wp) is not None]
            if starts and item['month'] < min(starts):
                warnings.append(f'{item["where"]}: {item["id"]} is due before its work packages start')

    if not plan['risks']:
        incomplete.append(f'{work_plan.MANIFEST.as_posix()}: no critical risks (\\HERisk) for table 3.1e')
    for item in plan['risks']:
        for key in ('title', 'wps', 'likelihood', 'severity', 'description', 'mitigation'):
            need(item, key, 'mitigation measures' if key == 'mitigation' else None)
        for key in ('likelihood', 'severity'):
            if item[key] and item[key] not in RATINGS:
                errors.append(f'{item["where"]}: {item["id"]} {key} {item[key]!r} is not one of {", ".join(RATINGS)}')

    # Dependency cycles: depth-first search over "after" edges.
    state = {}

    def visit(identifier, path):
        state[identifier] = 'open'
        for other in tasks[identifier]['after']:
            if state.get(other) == 'open':
                cycle = path[path.index(other):] + [other]
                errors.append(f'{tasks[other]["where"]}: dependency cycle {" -> ".join(cycle)}')
            elif other not in state:
                visit(other, path + [other])
        state[identifier] = 'done'
    for identifier in tasks:
        if identifier not in state:
            visit(identifier, [identifier])

    deliverables = [d for wp in plan['work_packages'] for d in wp['deliverables']]
    if not any(d['type'] == 'DMP' and d['month'] and d['month'] <= EARLY for d in deliverables):
        warnings.append(f'No data management plan (type DMP) is due by month {EARLY}')
    # ponytail: recognised by title; give the plan an explicit type if calls start requiring one.
    if not any(d['title'] and re.search(r'dissemination', d['title'], re.I) and
               re.search(r'exploitation', d['title'], re.I) and d['month'] and d['month'] <= EARLY
               for d in deliverables):
        warnings.append(f'No plan for dissemination and exploitation is due by month {EARLY}')
    for acronym in numbers:
        if acronym not in involved_anywhere:
            warnings.append(f'{acronym} takes part in no task')
    if plan['locations']:
        for partner in plan['participants']:
            if not partner['location']:
                warnings.append(f'{partner["acronym"]} has no \\HEPartnerLocation, so the partner map omits it')

    effort = None
    if workbook:
        from budget_excel import read_workbook
        try:
            excel = read_workbook(workbook, root, funding)
        except ValueError as error:
            errors.append(f'Effort cross-check: cannot read {workbook}: {error}')
            excel = None
        if excel:
            effort = cross_check(plan, excel, names, entity, errors, incomplete)
    else:
        notices.append('Effort cross-check skipped: no Excel budget (BUDGET_XLSX is empty)')
    if effort is not None:
        plan['effort'] = effort
    if strict:
        errors.extend(incomplete)
    return {'strict': strict, 'plan': plan, 'errors': errors, 'warnings': warnings,
            'incomplete': incomplete, 'notices': notices,
            'effort_checked': effort is not None}


def cross_check(plan, excel, names, entity, errors, incomplete):
    """Budget effort against participation, per entity and work package."""
    wps = [wp['id'] for wp in plan['work_packages']]
    if excel['work_packages'] != wps:
        errors.append(f'budget.xlsx work packages ({", ".join(excel["work_packages"])}) differ from the '
                      f'work plan ({", ".join(wps)}); run make budget-sync')
        return None
    by_number = {str(p['number']): p['acronym'] for p in plan['participants']}
    order = {p['acronym']: p['number'] for p in plan['participants']}
    effort = {row['acronym']: row['effort'] for row in excel['rows']}
    for wp in plan['work_packages']:
        leader = by_number.get(excel['leaders'].get(wp['id']))
        if leader and wp['lead'] in names and leader not in names[wp['lead']]:
            errors.append(f'{wp["id"]}: the EFFORT sheet names {leader} as leader, the work plan '
                          f'{wp["lead"]}; run make budget-sync')
    for wp in plan['work_packages']:
        roles = {}  # acronym -> where it takes part
        for name in [wp['lead']] if wp['lead'] else []:
            for acronym in names.get(name, ()):
                roles.setdefault(acronym, []).append('leader')
        for task in wp['tasks']:
            for name in task['participants']:
                for acronym in names.get(name, ()):
                    roles.setdefault(acronym, []).append(task['id'])
        for group in sorted(set(entity.values()), key=lambda g: min(order[a] for a in g)):
            label = '+'.join(sorted(group, key=order.get))
            values = [effort.get(a, {}).get(wp['id']) for a in group]
            known = sum((Decimal(v) for v in values if v is not None), Decimal(0))
            missing = any(v is None for v in values)
            taking = sorted({r for a in group for r in roles.get(a, ())})
            if known > 0 and not taking:
                errors.append(f'{label}: {known} PM in {wp["id"]}, but takes part in none of its tasks and does not lead it')
            elif taking and known == 0 and not missing:
                errors.append(f'{label}: takes part in {wp["id"]} ({", ".join(taking)}) but has 0 PM there')
            elif taking and known == 0:
                incomplete.append(f'{label}: person-months for {wp["id"]} are not entered '
                                  f'(takes part: {", ".join(taking)})')
    return {acronym: values for acronym, values in effort.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--strict', action='store_true')
    parser.add_argument('--funding', choices=('standard', 'lump-sum'), default=os.environ.get('FUNDING') or 'standard')
    parser.add_argument('--workbook', type=Path)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--output-dir', type=Path,
                        help='also write work-plan.yaml (with budget effort), .csv, -timeline.txt and -load.md here')
    args = parser.parse_args()
    root = args.root.resolve()
    workbook = args.workbook or os.environ.get(
        'BUDGET_XLSX', str(root / 'budget.xlsx') if (root / 'budget.xlsx').exists() else '')
    try:
        report = check(root, args.strict, args.funding, workbook or None)
    except (OSError, ValueError, UnicodeError) as error:
        print(f'Cannot check the work plan: {error}', file=sys.stderr)
        return 2
    plan = report.pop('plan')
    if args.output_dir:
        work_plan.write_outputs(plan, args.output_dir)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    tasks = sum(len(wp['tasks']) for wp in plan['work_packages'])
    print(f'Work plan: {len(plan["work_packages"])} work package(s), {tasks} task(s), '
          f'{len(plan["milestones"])} milestone(s), {len(plan["risks"])} risk(s)')
    for message in report['notices']:
        print('NOTE:', message)
    for message in report['warnings']:
        print('WARN:', message)
    for message in report['errors']:
        print('FAIL:', message)
    if report['incomplete'] and not args.strict:
        print(f'Draft: {len(report["incomplete"])} incomplete work-plan item(s); see the JSON report or make strict.')
    print(f'{"FAIL" if report["errors"] else "PASS"}: work-plan checks ({len(report["errors"])} errors)')
    return 1 if report['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
