#!/usr/bin/env python3
"""Read the TeX work plan (part-b/work-plan/) into plain data, as he-workplan26.sty does.

Identifiers follow document order: WP<n>, T<n>.<m>, D<n>.<k>, MS<j>, R<i>. Work-package
spans and participants are inferred from tasks. Partner groups come from Part A
(an affiliated entity linked to its beneficiary) and from \\HEPartnerGroup.
The result is written as YAML with the standard library only.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from admin_data import (PARTNER_NAME, ROOT, group, metadata_macros, read_manifest, read_source,
                        record_values, strip_comments, text_value)

MANIFEST = Path('part-b/work-plan/work-plan.tex')
KEYS = {
    'work_package': {'title', 'lead', 'objectives', 'description'},
    'task': {'title', 'lead', 'participants', 'months', 'after'},
    'deliverable': {'title', 'description', 'lead', 'type', 'dissemination', 'month', 'updates', 'tasks'},
    'milestone': {'title', 'wps', 'month', 'verification'},
    'risk': {'title', 'wps', 'likelihood', 'severity', 'description', 'mitigation'},
}
LISTS = {'participants', 'months', 'after', 'updates', 'tasks', 'wps'}
TOKEN = re.compile(r'\\(?:(begin|end)\s*\{(HEWorkPackage|HETask)\}|'
                   r'(HEDeliverable|HEMilestone|HERisk|HEPartnerGroup|HEPartnerLocation|input)(?![A-Za-z@]))')
# Organisation types shown on the partner map, from the Part A legal-status answers (first match).
KINDS = (('organisation.higher_education', 'Higher education'), ('organisation.research_organisation', 'Research'),
         ('organisation.sme_self_declared', 'SME'), ('organisation.public_body', 'Public body'))


def split_top(text: str) -> list[str]:
    """Split on commas outside braces."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(text):
        char = text[i]
        if char == '\\':
            i += 2
            continue
        depth += char == '{'
        depth -= char == '}'
        if char == ',' and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return [part.strip() for part in parts if part.strip()]


def unbrace(text: str) -> str:
    text = text.strip()
    if text.startswith('{'):
        inner, end = group(text, 0)
        if end == len(text):
            return inner.strip()
    return text


def keyvals(text: str) -> dict[str, str]:
    values = {}
    for part in split_top(text):
        key, sep, value = part.partition('=')
        key = key.strip()
        if not sep or not re.fullmatch(r'[a-z]+', key):
            raise ValueError(f'expected key=value, found {part[:40]!r}')
        if key in values:
            raise ValueError(f'duplicate key {key}')
        values[key] = unbrace(value)
    return values


def months(text: str) -> list[list[int]]:
    """'1-6, 18-24' (optional M prefix) -> [[1, 6], [18, 24]]."""
    segments = []
    for part in split_top(text):
        match = re.fullmatch(r'M?\s*([0-9]+)\s*(?:-+\s*M?\s*([0-9]+))?', part.strip())
        if not match:
            raise ValueError(f'invalid month range {part!r}; use for example 1-6, 18-24')
        start = int(match.group(1))
        segments.append([start, int(match.group(2) or start)])
    return segments


def month(text: str) -> int:
    match = re.fullmatch(r'M?\s*([0-9]+)', text.strip())
    if not match:
        raise ValueError(f'invalid month {text!r}')
    return int(match.group(1))


def partners(root: Path) -> list[dict]:
    """Participants from the Part A manifest: links, town, country and organisation type."""
    macros = metadata_macros(root)
    result = []
    for path in read_manifest(root):
        number, acronym = PARTNER_NAME.fullmatch(path.name).groups()
        source = read_source(path, macros)
        records = [r for r in source.records if r.kind == 'participant' and len(r.path) == 1]
        values = record_values(records[0]) if records else {}
        links = [record_values(r).get('link.participant_number') for r in source.records
                 if r.kind == 'participant_link']
        text = lambda key: values[key].text if key in values and not values[key].missing else ''
        kind = next((label for key, label in KINDS if text(key).casefold() in ('yes', 'true')), 'Other')
        result.append({'number': int(number), 'acronym': acronym, 'role': text('participant.role'),
                       'links': [int(v.text) for v in links if v and v.text.isdigit()],
                       'town': text('organisation.town'), 'country': text('organisation.country'),
                       'kind': kind, 'location': None})
    return result


class Reader:
    def __init__(self, root: Path):
        self.root = root
        self.macros = metadata_macros(root)
        self.plan = {'groups': {}, 'locations': {}, 'work_packages': [], 'milestones': [], 'risks': []}
        self.issues = []          # (location, message): structural errors found while reading
        self.labels = {}          # label -> identifier
        self.wp = self.task = None
        self.raw = []             # items whose text may hold \ref to resolve after reading

    def warn(self, where, message):
        self.issues.append(f'{where}: {message}')

    def item(self, kind, label, raw, where, parent=None):
        try:
            values = keyvals(raw)
        except ValueError as error:
            self.warn(where, str(error))
            values = {}
        for key in sorted(set(values) - KEYS[kind]):
            self.warn(where, f'{kind.replace("_", " ")} does not use key {key!r}')
            del values[key]
        label = label.strip()
        if label in self.labels:
            self.warn(where, f'duplicate label {label}')
        data = {'id': None, 'label': label, 'where': where}
        order = ('title', 'lead', 'participants', 'months', 'after', 'type', 'dissemination', 'month',
                 'updates', 'tasks', 'wps', 'likelihood', 'severity', 'objectives', 'description',
                 'verification', 'mitigation')
        for key in sorted(KEYS[kind], key=order.index):
            value = values.get(key, '')
            try:
                if key == 'months':
                    data[key] = months(value)
                elif key == 'month':
                    data[key] = month(value) if value else None
                elif key == 'updates':
                    data[key] = [month(v) for v in split_top(value)]
                elif key in LISTS:
                    data[key] = split_top(value)
                elif key == 'lead':
                    data[key] = value.strip()
                else:
                    data[key] = value
            except ValueError as error:
                self.warn(where, f'{key}: {error}')
                data[key] = [] if key in LISTS else None
        self.raw.append(data)
        return data

    def scan(self, relative: Path, depth=0):
        path = self.root / relative
        if depth > 5 or not path.is_file():
            raise ValueError(f'{relative.as_posix()} is missing')
        text = strip_comments(path.read_text(encoding='utf-8'))
        cursor = 0
        for match in TOKEN.finditer(text):
            if match.start() < cursor:
                continue
            line = text.count('\n', 0, match.start()) + 1
            where = f'{relative.as_posix()}:{line}'
            action, env, command = match.groups()
            cursor = match.end()
            args = []
            count = {'input': 1}.get(command, 2)
            if action != 'end':
                try:
                    for _ in range(count):
                        value, cursor = group(text, cursor)
                        args.append(value)
                except ValueError as error:
                    raise ValueError(f'{where}: {error}') from error
            if command == 'input':
                target = Path(args[0].strip())
                if target.suffix != '.tex':
                    target = target.with_suffix('.tex')
                self.scan(target, depth + 1)
            elif command == 'HEPartnerLocation':
                name = args[0].strip()
                match = re.fullmatch(r'\s*(-?[0-9]+(?:\.[0-9]+)?)\s*,\s*(-?[0-9]+(?:\.[0-9]+)?)\s*', args[1])
                if name in self.plan['locations']:
                    self.warn(where, f'location of {name} is declared twice')
                if not match or abs(float(match.group(1))) > 90 or abs(float(match.group(2))) > 180:
                    self.warn(where, f'location of {name}: expected "latitude, longitude" in decimal degrees')
                else:
                    self.plan['locations'][name] = [float(match.group(1)), float(match.group(2))]
            elif command == 'HEPartnerGroup':
                name = args[0].strip()
                if name in self.plan['groups']:
                    self.warn(where, f'group {name} is declared twice')
                self.plan['groups'][name] = split_top(args[1])
            elif action == 'begin' and env == 'HEWorkPackage':
                if self.wp:
                    raise ValueError(f'{where}: work package inside {self.wp["id"]}')
                self.wp = self.item('work_package', args[0], args[1], where)
                self.wp.update(id=f'WP{len(self.plan["work_packages"]) + 1}', tasks=[], deliverables=[])
                self.plan['work_packages'].append(self.wp)
                self.labels[self.wp['label']] = self.wp['id']
            elif action == 'end' and env == 'HEWorkPackage':
                if not self.wp or self.task:
                    raise ValueError(f'{where}: unmatched end of HEWorkPackage')
                self.wp = None
            elif action == 'begin' and env == 'HETask':
                if not self.wp or self.task:
                    raise ValueError(f'{where}: a task must sit directly inside a work package')
                number = self.wp['id'][2:]
                self.task = self.item('task', args[0], args[1], where)
                self.task['id'] = f'T{number}.{len(self.wp["tasks"]) + 1}'
                self.task['description'] = ''
                self.task['body_start'] = cursor
                self.wp['tasks'].append(self.task)
                self.labels[self.task['label']] = self.task['id']
            elif action == 'end' and env == 'HETask':
                if not self.task:
                    raise ValueError(f'{where}: unmatched end of HETask')
                self.task['description'] = text[self.task.pop('body_start'):match.start()]
                self.task = None
            elif command == 'HEDeliverable':
                if not self.wp or self.task:
                    raise ValueError(f'{where}: a deliverable must sit directly inside a work package')
                item = self.item('deliverable', args[0], args[1], where)
                item['id'] = f'D{self.wp["id"][2:]}.{len(self.wp["deliverables"]) + 1}'
                self.wp['deliverables'].append(item)
                self.labels[item['label']] = item['id']
            elif command == 'HEMilestone':
                if self.wp:
                    raise ValueError(f'{where}: milestones belong outside work packages')
                item = self.item('milestone', args[0], args[1], where)
                item['id'] = f'MS{len(self.plan["milestones"]) + 1}'
                self.plan['milestones'].append(item)
                self.labels[item['label']] = item['id']
            elif command == 'HERisk':
                if self.wp:
                    raise ValueError(f'{where}: risks belong outside work packages')
                item = self.item('risk', args[0], args[1], where)
                item['id'] = f'R{len(self.plan["risks"]) + 1}'
                self.plan['risks'].append(item)
                self.labels[item['label']] = item['id']
        if self.wp and depth > 0:
            raise ValueError(f'{relative.as_posix()}: {self.wp["id"]} is not closed in its file')

    def text(self, raw):
        """Plain text with \\ref{label} resolved; None when blank or a placeholder."""
        if raw is None:
            return None
        raw = re.sub(r'\\ref\s*\{([^{}]*)\}', lambda m: self.labels.get(m.group(1).strip(), '??'), raw)
        value = text_value(raw, self.macros)
        return None if value.missing or not value.text else value.text

    def resolve(self, labels, kind, where):
        found = []
        for label in labels:
            identifier = self.labels.get(label)
            if not identifier or not identifier.startswith(kind):
                self.warn(where, f'{label!r} is not a {dict(T="task", WP="work package")[kind]} label')
            else:
                found.append(identifier)
        return found


def read(root: Path = ROOT) -> dict:
    """The work plan with inferred fields; plan['issues'] lists structural errors."""
    root = Path(root).resolve()
    reader = Reader(root)
    reader.scan(MANIFEST)
    if reader.wp:
        raise ValueError(f'{MANIFEST.as_posix()}: {reader.wp["id"]} is not closed')
    plan = reader.plan
    macros = reader.macros
    duration = macros.get('HEDuration', '').strip()
    plan_partners = partners(root)
    plan.update(project={'acronym': text_value(macros.get('HEAcronym', ''), macros).text,
                         'title': text_value(macros.get('HEProjectTitle', ''), macros).text,
                         'duration': int(duration) if duration.isdigit() else None},
                participants=plan_partners)
    for partner in plan_partners:
        partner['location'] = plan['locations'].get(partner['acronym'])
    for name in plan['locations']:
        if name not in {p['acronym'] for p in plan_partners}:
            reader.warn(MANIFEST.as_posix(), f'location for {name!r}, which is not a Part A short name')
    for wp in plan['work_packages']:
        wp['title'], wp['objectives'] = reader.text(wp['title']), reader.text(wp['objectives'])
        wp['description'] = reader.text(wp['description'])  # optional introduction (compact table 3.1b)
        for task in wp['tasks']:
            task['title'], task['description'] = reader.text(task['title']), reader.text(task['description'])
            task['after'] = reader.resolve(task['after'], 'T', task['where'])
            # The leader takes part in its task.
            task['participants'] = list(dict.fromkeys(([task['lead']] if task['lead'] else []) + task['participants']))
        for item in wp['deliverables']:
            item['title'], item['description'] = reader.text(item['title']), reader.text(item['description'])
            item['tasks'] = reader.resolve(item['tasks'], 'T', item['where'])
        segments = [s for task in wp['tasks'] for s in task['months']]
        wp['start'] = min((s[0] for s in segments), default=None)
        wp['end'] = max((s[1] for s in segments), default=None)
        names = ([wp['lead']] if wp['lead'] else []) + [n for task in wp['tasks'] for n in task['participants']]
        wp['participants'] = list(dict.fromkeys(names))
    for item in plan['milestones']:
        item['title'], item['verification'] = reader.text(item['title']), reader.text(item['verification'])
        item['wps'] = reader.resolve(item['wps'], 'WP', item['where'])
    for item in plan['risks']:
        for key in ('title', 'likelihood', 'severity', 'description', 'mitigation'):
            item[key] = reader.text(item[key])
        item['wps'] = reader.resolve(item['wps'], 'WP', item['where'])
    plan['labels'] = reader.labels
    plan['issues'] = reader.issues
    return plan


def entities(plan: dict) -> tuple[dict[str, set[str]], dict[str, frozenset[str]]]:
    """(name -> partner acronyms, acronym -> its budget/leading entity).

    Groups merge their members into one entity; so does an affiliated entity
    linked in Part A to another participant.
    """
    acronyms = {p['acronym'] for p in plan['participants']}
    by_number = {p['number']: p['acronym'] for p in plan['participants']}
    names = {a: {a} for a in acronyms}
    for name, members in plan['groups'].items():
        names.setdefault(name, set()).update(m for m in members if m in acronyms)
    parent = {a: a for a in acronyms}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    pairs = [(m, n) for members in names.values() for m in members for n in members]
    pairs += [(p['acronym'], by_number[n]) for p in plan['participants']
              if p['role'] == 'affiliated' for n in p['links'] if n in by_number]
    for a, b in pairs:
        parent[find(a)] = find(b)
    groups = {}
    for a in acronyms:
        groups.setdefault(find(a), set()).add(a)
    return names, {a: frozenset(groups[find(a)]) for a in acronyms}


def budget_layout(plan: dict) -> tuple[list[str], dict[str, str]]:
    """Work packages and their leader sheets (N-ACRONYM) for the budget workbook."""
    names, _ = entities(plan)
    order = [p['acronym'] for p in plan['participants']]
    sheets = {p['acronym']: f'{p["number"]}-{p["acronym"]}' for p in plan['participants']}
    leaders = {}
    for wp in plan['work_packages']:
        members = [a for a in order if a in names.get(wp['lead'], ())]
        if members:
            leaders[wp['id']] = sheets[members[0]]
    return [wp['id'] for wp in plan['work_packages']], leaders


def public(plan: dict) -> dict:
    """The plan as written to YAML: no parser bookkeeping."""
    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if k not in ('where',)}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value
    return clean({k: plan[k] for k in ('project', 'participants', 'groups', 'work_packages', 'milestones', 'risks')
                  if k in plan} | ({'effort': plan['effort']} if 'effort' in plan else {}))


def yaml(value, indent=0) -> str:
    """Block-style YAML; lists of scalars (or of scalar lists) stay inline."""
    pad = '  ' * indent
    flat = lambda v: not isinstance(v, (dict, list)) or \
        isinstance(v, list) and all(not isinstance(x, (dict, list)) for x in v)
    if isinstance(value, dict):
        if not value:
            return '{}'
        lines = []
        for key, item in value.items():
            block = isinstance(item, dict) and item or isinstance(item, list) and not all(map(flat, item))
            lines.append(f'{pad}{key}:' + ('\n' + yaml(item, indent + 1) if block else ' ' + yaml(item)))
        return '\n'.join(lines)
    if isinstance(value, list):
        if all(map(flat, value)):
            return '[' + ', '.join(yaml(v) for v in value) + ']'
        return '\n'.join(f'{pad}- ' + yaml(item, indent + 1).lstrip() for item in value)
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    plain = re.fullmatch(r'[A-Za-z][A-Za-z0-9 .:/()_+-]*', text) and not re.search(r': | #|:$', text) \
        and text.lower() not in ('null', 'true', 'false', 'yes', 'no', 'on', 'off', 'y', 'n')
    return text if plain else json.dumps(text, ensure_ascii=False)


def table_csv(plan: dict) -> str:
    """One row per work package, task, deliverable, milestone and risk."""
    import csv
    import io
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    write = lambda values: writer.writerow(['' if v is None else v for v in values])
    write(['kind', 'id', 'work_package', 'title', 'lead', 'start', 'end', 'participants'])
    for wp in plan['work_packages']:
        write(['work package', wp['id'], wp['id'], wp['title'], wp['lead'], wp['start'], wp['end'],
                         ';'.join(wp['participants'])])
        for task in wp['tasks']:
            write(['task', task['id'], wp['id'], task['title'], task['lead'],
                             min((a for a, _ in task['months']), default=''),
                             max((b for _, b in task['months']), default=''), ';'.join(task['participants'])])
        for item in wp['deliverables']:
            write(['deliverable', item['id'], wp['id'], item['title'], item['lead'],
                             item['month'], item['month'], ''])
    for item in plan['milestones']:
        write(['milestone', item['id'], ';'.join(item['wps']), item['title'], '', item['month'],
                         item['month'], ''])
    for item in plan.get('risks', []):
        write(['risk', item['id'], ';'.join(item['wps']), item['title'], '', '', '', ''])
    return out.getvalue()


def revision(identifier: str, index: int) -> str:
    """D1.2, D1.2', D1.2'' ... for a deliverable and its updates."""
    return identifier + "'" * index


def timeline(plan: dict) -> str:
    """Month-by-month events: deliverables, task and work-package starts, pauses and ends, milestones."""
    duration = plan['project']['duration'] or max(
        [wp['end'] or 0 for wp in plan['work_packages']] + [m['month'] or 0 for m in plan['milestones']] + [1])
    events = {m: [] for m in range(1, duration + 1)}

    def add(month, priority, text):
        if month in events:
            events[month].append((priority, text))
    for wp in plan['work_packages']:
        add(wp['start'], 3, f'{wp["id"]} starts')
        add(wp['end'], 2, f'{wp["id"]} ends')
        for task in wp['tasks']:
            periods = sorted(task['months'])
            for index, (start, end) in enumerate(periods):
                add(start, 4, f'{task["id"]} {"starts" if index == 0 else "resumes"}')
                add(end, 1, f'{task["id"]} {"ends" if index == len(periods) - 1 else "pauses"}')
        for item in wp['deliverables']:
            for index, month in enumerate([item['month']] + item['updates']):
                add(month, 0, revision(item['id'], index))
    due = {}
    for item in plan['milestones']:
        due.setdefault(item['month'], []).append(item)
    lines = ['Project start']
    for month, items in events.items():
        items.sort(key=lambda e: e[0])
        lines.append(f'M{month}: ' + (', '.join(text for _, text in items) if items else '-'))
        for milestone in due.get(month, []):
            lines.append(f'### {milestone["id"]}: {milestone["title"] or "[title]"} '
                         f'({", ".join(milestone["wps"]) or "no work package"})')
    lines.append('Project end')
    return '\n'.join(lines) + '\n'


def load(plan: dict) -> str:
    """Markdown table of each participant's leads and involvement."""
    names, _ = entities(plan)
    rows = []
    for partner in plan['participants']:
        mine = lambda name: partner['acronym'] in names.get(name, ())
        wps = plan['work_packages']
        tasks = [t for wp in wps for t in wp['tasks']]
        joined = [t for t in tasks if any(mine(n) for n in t['participants'])]
        rows.append([f'{partner["number"]} / {partner["acronym"]}',
                     sum(mine(wp['lead']) for wp in wps), sum(mine(t['lead']) for t in tasks),
                     sum(mine(d['lead']) for wp in wps for d in wp['deliverables']),
                     sum(any(mine(n) for n in wp['participants']) for wp in wps),
                     len(joined), sum(b - a + 1 for t in joined for a, b in t['months'])])
    head = ['Participant', 'WP leads', 'Task leads', 'Deliverable leads', 'WPs', 'Tasks', 'Task-months']
    lines = ['| ' + ' | '.join(head) + ' |', '| --- |' + ' ---: |' * (len(head) - 1)]
    lines += ['| ' + ' | '.join(str(v) for v in row) + ' |' for row in rows]
    return '# Partner load\n\nLeads and involvement from the work plan; task-months add the active months of every task joined.\n\n' \
        + '\n'.join(lines) + '\n'


def write_outputs(plan: dict, directory: Path) -> list[Path]:
    """work-plan.yaml, .csv, -timeline.txt and -load.md in `directory`."""
    directory.mkdir(parents=True, exist_ok=True)
    outputs = {'work-plan.yaml': yaml(public(plan)) + '\n', 'work-plan.csv': table_csv(plan),
               'work-plan-timeline.txt': timeline(plan), 'work-plan-load.md': load(plan)}
    for name, text in outputs.items():
        (directory / name).write_text(text, encoding='utf-8')
    return [directory / name for name in outputs]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'build')
    args = parser.parse_args()
    try:
        plan = read(args.root)
    except (OSError, ValueError, UnicodeError) as error:
        print(f'Cannot read the work plan: {error}', file=sys.stderr)
        return 2
    written = write_outputs(plan, args.output_dir)
    print(f'Wrote {", ".join(p.name for p in written)}: {len(plan["work_packages"])} work package(s), '
          f'{len(plan["milestones"])} milestone(s)')
    for issue in plan['issues']:
        print('FAIL:', issue)
    return 1 if plan['issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
