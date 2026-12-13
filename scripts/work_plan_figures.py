#!/usr/bin/env python3
"""Draw the work plan: Gantt charts and a PERT chart as TikZ, and a partner map.

The TikZ files need no extra TeX package and use the document fonts. The map
needs matplotlib and cartopy (requirements.txt); without them it is
skipped and Part B shows a visible placeholder instead.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys

from admin_data import ROOT
from budget_excel import tex
import work_plan

WIDTH = 180.0      # mm, the Part B line width
CHUNK = 215.0      # mm of rows per picture; longer task charts continue in another picture
BAR = 4.6          # mm, room for a \small name inside the bar
SLOT = 3.6         # mm for a row of deliverable labels above or below a bar
CHAR = 1.75        # mm, average width of a \small character, to estimate whether a name fits
# One colour per participant (Part A order), then per declared group: the same in every figure.
# ponytail: 20 colours, then they repeat; more needs a generated palette.
PALETTE = ('#8dd3c7', '#ffffb3', '#bebada', '#fb8072', '#80b1d3', '#fdb462', '#b3de69', '#fccde5',
           '#bc80bd', '#e5c494', '#ffed6f', '#a6cee3', '#fb9a99', '#cab2d6', '#ccebc5', '#66c2a5',
           '#fc8d62', '#8da0cb', '#e78ac3', '#a6d854')
NOBODY = '#d9d9d9'  # no leader given


def palette(plan):
    """Leader name -> hex colour, for participants and groups."""
    names = [p['acronym'] for p in plan['participants']] + list(plan['groups'])
    return {name: PALETTE[index % len(PALETTE)] for index, name in enumerate(names)}


def colour_name(plan, leader):
    names = list(palette(plan))
    return f'helead{names.index(leader) + 1}' if leader in names else 'heleadnone'


def colour_definitions(plan):
    lines = [rf'\definecolor{{heleadnone}}{{HTML}}{{{NOBODY[1:].upper()}}}']
    for index, (name, value) in enumerate(palette(plan).items(), 1):
        lines.append(rf'\definecolor{{helead{index}}}{{HTML}}{{{value[1:].upper()}}}')
    return lines


def legend(plan, leaders, extra=''):
    """A line naming the colour of each leader, in participant order."""
    def swatch(colour):
        return rf'{{\setlength{{\fboxsep}}{{0pt}}\fcolorbox{{black!60}}{{{colour}}}{{\rule{{0pt}}{{1.6ex}}\rule{{2.2ex}}{{0pt}}}}}}'
    entries = []
    for name in palette(plan):
        if name in leaders:
            members = plan['groups'].get(name)
            label = tex(name) + (f' ({", ".join(tex(m) for m in members)})' if members else '')
            entries.append(rf'\mbox{{{swatch(colour_name(plan, name))}~{label}}}')
    if any(leader not in palette(plan) for leader in leaders):
        entries.append(rf'\mbox{{{swatch("heleadnone")}~no~leader}}')
    return (r'\par\noindent{\footnotesize\textbf{Leaders:} ' + r'\quad '.join(entries) +
            (r'\par\noindent ' + extra if extra else '') + '}')


def duration_of(plan):
    ends = [wp['end'] or 0 for wp in plan['work_packages']] + [m['month'] or 0 for m in plan['milestones']]
    return plan['project']['duration'] or max(ends + [12])


def name(value, fallback):
    return tex(value) if value else rf'\HEPlaceholder{{{fallback}}}'


class Gantt:
    def __init__(self, plan):
        self.plan = plan
        self.duration = duration_of(plan)

    def x(self, month):
        return WIDTH * month / self.duration

    def header(self, bottom):
        """(grid and milestones under the bars, axis and labels over them) from y=0 to `bottom`."""
        step = 3 if self.duration <= 48 else 6
        grid, out = [], []
        out.append(rf'\draw[black!60] (0,0) -- ({WIDTH:.2f},0);')
        for month in range(1, self.duration + 1):
            x = self.x(month)
            if month % 12 == 0 and month != self.duration:
                grid.append(rf'\draw[black!45] ({x:.2f},0) -- ({x:.2f},{bottom:.2f});')
            elif month % step == 0:
                grid.append(rf'\draw[black!12] ({x:.2f},0) -- ({x:.2f},{bottom:.2f});')
            if month % step == 0 or month == 1:
                text = rf'\textbf{{M{month}}}' if month % 12 == 0 else f'M{month}'
                out.append(rf'\node[anchor=south,inner sep=1pt,font=\footnotesize] at ({x - WIDTH / self.duration / 2:.2f},0) {{{text}}};')
        out.append(rf'\draw[black!60] (0,0) rectangle ({WIDTH:.2f},{bottom:.2f});')
        due = {}
        for milestone in self.plan['milestones']:
            if milestone['month']:
                due.setdefault(milestone['month'], []).append(milestone['id'])
        previous = -100
        level = 0
        for month in sorted(due):
            x = self.x(month)
            level = 1 - level if x - previous < 12 else 0
            previous = x
            grid.append(rf'\draw[red!75!black,dashed,thick] ({x:.2f},0) -- ({x:.2f},{bottom:.2f});')
            out.append(rf'\node[anchor=south,inner sep=1pt,font=\footnotesize\bfseries,text=red!75!black] '
                       rf'at ({x:.2f},{4.2 + 3.4 * level:.2f}) {{{", ".join(due[month])}}};')
        return grid, out

    def events(self, row, events):
        """Place deliverable labels above or below the bar, avoiding overlaps."""
        ends = {'above': -100.0, 'below': -100.0}
        placed = []
        for month in sorted(events):
            label = ', '.join(text for text, _ in events[month])
            x = self.x(month)
            width = len(label.replace('$', '')) * 1.6 + 1
            # Near the chart edges a label extends inwards from its marker.
            left = min(max(x - width / 2, 0), WIDTH - width)
            align = ' west' if left > x - width / 2 else ' east' if left < x - width / 2 else ''
            side = 'above' if left > ends['above'] else 'below' if left > ends['below'] else 'above'
            ends[side] = left + width
            placed.append((x, label, side, all(update for _, update in events[month]), align))
        row['placed'] = placed
        row['above'] = any(p[2] == 'above' for p in placed)
        row['below'] = any(p[2] == 'below' for p in placed)

    def label(self, row, bar):
        """The name inside the widest bar segment, else beside the bar where it fits."""
        width = len(row['plain']) * CHAR + 2
        font = r'\small\bfseries' if row.get('bold') else r'\small'
        segments = [(self.x(a - 1), self.x(b)) for a, b in row['segments']]
        if not segments:
            return rf'\node[anchor=west,inner sep=1pt,font={font}] at (1,{bar:.2f}) {{{row["name"]}}};'
        left, right = max(segments, key=lambda s: s[1] - s[0])
        outside = r',fill=white,fill opacity=0.8,text opacity=1'
        if right - left >= width:
            return rf'\node[anchor=west,inner sep=1pt,font={font}] at ({left + 0.5:.2f},{bar:.2f}) {{{row["name"]}}};'
        end, start = max(s[1] for s in segments), min(s[0] for s in segments)
        if end + width <= WIDTH:
            return rf'\node[anchor=west,inner sep=1pt,font={font}{outside}] at ({end + 0.5:.2f},{bar:.2f}) {{{row["name"]}}};'
        if start - width >= 0:
            return rf'\node[anchor=east,inner sep=1pt,font={font}{outside}] at ({start - 0.5:.2f},{bar:.2f}) {{{row["name"]}}};'
        # ponytail: a name longer than every free stretch overflows its bar; shorten the title.
        return rf'\node[anchor=west,inner sep=1pt,font={font}] at ({left + 0.5:.2f},{bar:.2f}) {{{row["name"]}}};'

    def draw(self, rows):
        """One tikzpicture per chunk of rows; rows carry name, segments, leader and events."""
        pictures, chunk, used = [], [], 0.0
        for row in rows:
            self.events(row, row.get('events', {}))
            row['height'] = BAR + 1.6 + SLOT * (row['above'] + row['below'])
            if chunk and used + row['height'] > CHUNK and row.get('starts_group'):
                pictures.append(chunk)
                chunk, used = [], 0.0
            chunk.append(row)
            used += row['height']
        if chunk:
            pictures.append(chunk)
        output = ['% Generated by scripts/work_plan_figures.py from part-b/work-plan/; do not edit.',
                  *colour_definitions(self.plan)]
        for chunk in pictures:
            y = 0.0
            body = []
            for row in chunk:
                top = y
                y -= row['height']
                bar = top - 0.8 - SLOT * row['above'] - BAR / 2
                if row.get('starts_group') and top < 0:
                    body.append(rf'\draw[black!40] (0,{top:.2f}) -- ({WIDTH:.2f},{top:.2f});')
                fill = colour_name(self.plan, row['leader'])
                for start, end in row['segments']:
                    body.append(rf'\filldraw[fill={fill},draw=black!{70 if row.get("bold") else 45},'
                                rf'line width={0.6 if row.get("bold") else 0.3}pt] '
                                rf'({self.x(start - 1):.2f},{bar - BAR / 2:.2f}) rectangle '
                                rf'({self.x(end):.2f},{bar + BAR / 2:.2f});')
                body.append(self.label(row, bar))
                for x, label, side, update, align in row['placed']:
                    edge, anchor, offset = ((bar + BAR / 2, 'south', 0.9) if side == 'above'
                                            else (bar - BAR / 2, 'north', -0.9))
                    body.append(rf'\filldraw[fill={"white" if update else "black"},draw=black] '
                                rf'({x:.2f},{edge:.2f}) circle (0.75);')
                    body.append(rf'\node[anchor={anchor}{align},inner sep=0.5pt,font=\footnotesize] '
                                rf'at ({x:.2f},{edge + offset:.2f}) {{{label}}};')
            grid, overlay = self.header(y)
            output.append('\\par\\noindent\n' + '\n'.join([r'\begin{tikzpicture}[x=1mm,y=1mm]', *grid, *body,
                                                            *overlay, r'\end{tikzpicture}']))
        output.append(legend(self.plan, {row['leader'] for row in rows},
                             r"Deliverables: $\bullet$ first version, $\circ$ revision (D1.1$'$, D1.1$''$, \ldots); "
                             r"dashed lines: milestones."))
        return '\n'.join(output) + '\n'


def deliverable_events(items):
    """month -> [(label, is_update)] for a list of deliverables."""
    events = {}
    for item in items:
        for index, month in enumerate([item['month']] + item['updates']):
            if month:
                label = item['id'] + ("$" + "'" * index + "$" if index else '')
                events.setdefault(month, []).append((label, index > 0))
    return events


def wp_row(wp, **extra):
    return {'name': rf'{wp["id"]} {name(wp["title"], "title")}', 'plain': f'{wp["id"]} {wp["title"] or "[title]"}',
            'segments': [[wp['start'], wp['end']]] if wp['start'] else [], 'leader': wp['lead'], **extra}


def gantt_wps(plan):
    rows = [wp_row(wp, bold=True, events=deliverable_events(wp['deliverables'])) for wp in plan['work_packages']]
    return Gantt(plan).draw(rows)


def gantt_tasks(plan):
    rows = []
    for wp in plan['work_packages']:
        header = wp_row(wp, bold=True, events={}, starts_group=True)
        rows.append(header)
        task_rows = {}
        for task in wp['tasks']:
            task_rows[task['id']] = {'name': rf'{task["id"]} {name(task["title"], "title")}',
                                     'plain': f'{task["id"]} {task["title"] or "[title]"}',
                                     'segments': task['months'], 'leader': task['lead'], 'events': {}}
            rows.append(task_rows[task['id']])
        # A deliverable sits on the producing task active in its month (the latest one), else the header.
        for month, labels in deliverable_events(wp['deliverables']).items():
            for label, update in labels:
                identifier = label.split('$')[0]
                item = next(d for d in wp['deliverables'] if d['id'] == identifier)
                producers = [t for t in wp['tasks'] if t['id'] in item['tasks']]
                active = [t for t in producers if any(a <= month <= b for a, b in t['months'])]
                target = (active or producers)[-1:] if (active or producers) else []
                row = task_rows[target[0]['id']] if target else header
                row['events'].setdefault(month, []).append((label, update))
    return Gantt(plan).draw(rows)


def layers(nodes, edges):
    """Longest-path layering; a cycle is broken at its lowest-numbered work package."""
    predecessors = {n: {a for a, b in edges if b == n} for n in nodes}
    layer, remaining = {}, list(nodes)
    while remaining:
        ready = [n for n in remaining if predecessors[n] <= set(layer)] or remaining[:1]
        for n in ready:
            layer[n] = 1 + max((layer[p] for p in predecessors[n] if p in layer), default=-1)
            remaining.remove(n)
    return layer


def pert(plan):
    wps = plan['work_packages']
    owner = {t['id']: wp['id'] for wp in wps for t in wp['tasks']}
    edges = sorted({(owner[o], wp['id']) for wp in wps for t in wp['tasks'] for o in t['after']
                    if owner.get(o) and owner[o] != wp['id']},
                   key=lambda e: ([w['id'] for w in wps].index(e[0]), [w['id'] for w in wps].index(e[1])))
    linked = [wp['id'] for wp in wps if any(wp['id'] in e for e in edges)]
    first = next((i for i, wp in enumerate(wps) if wp['id'] in linked), len(wps))
    top = [wp for i, wp in enumerate(wps) if wp['id'] not in linked and i < first]
    bottom = [wp for i, wp in enumerate(wps) if wp['id'] not in linked and i >= first]
    layer = layers(linked, edges)
    count = max(layer.values(), default=-1) + 1
    gap = 9.0
    node = min(38.0, (WIDTH - gap * (count - 1)) / max(count, 1))
    columns = [[n for n in linked if layer[n] == i] for i in range(count)]
    position = {}
    for i, column in enumerate(columns):
        if i:  # barycentre ordering against the previous columns
            column.sort(key=lambda n: sum(position[a][1] for a, b in edges if b == n and a in position) /
                        max(1, sum(1 for a, b in edges if b == n and a in position)))
        for k, n in enumerate(column):
            position[n] = (node / 2 + i * (node + gap), -(k - (len(column) - 1) / 2) * 19.0)
    titles = {wp['id']: wp['title'] for wp in wps}
    fill = {wp['id']: colour_name(plan, wp['lead']) for wp in wps}
    out = ['% Generated by scripts/work_plan_figures.py from part-b/work-plan/; do not edit.',
           *colour_definitions(plan), r'\par\noindent', r'\begin{tikzpicture}[x=1mm,y=1mm,>=stealth]']
    for n, (x, y) in position.items():
        out.append(rf'\node[draw=black!60,fill={fill[n]},rounded corners=2pt,align=center,'
                   rf'text width={node - 3:.1f}mm,minimum height=12mm,inner sep=1.5pt,font=\small] ({n}) at ({x:.2f},{y:.2f}) '
                   rf'{{\textbf{{{n}}}\\ {name(titles[n], "title")}}};')
    arc, side = 0.0, 1
    for a, b in edges:
        span = layer[b] - layer[a]
        if span == 1:
            out.append(rf'\draw[->,thick,black!65] ({a}.east) to[out=0,in=180] ({b}.west);')
        else:
            side = -side
            height = 7 + 3 * abs(span)
            arc = max(arc, height)
            anchor = 'north' if side > 0 else 'south'
            out.append(rf'\draw[->,thick,black!65] ({a}.{anchor}) .. controls +(0,{side * height}) and '
                       rf'+(0,{side * height}) .. ({b}.{anchor});')
    ys = [y for _, y in position.values()] or [0.0]
    for band, sign in ((top, 1), (bottom, -1)):
        edge = (max(ys) if sign > 0 else min(ys)) + sign * (6 + arc + 5)
        for k, wp in enumerate(band if sign < 0 else reversed(band)):
            y = edge + sign * k * 11
            out.append(rf'\node[draw=black!60,fill={fill[wp["id"]]},rounded corners=2pt,'
                       rf'minimum width={WIDTH - 1:.1f}mm,minimum height=8mm,inner sep=1.5pt,font=\small] '
                       rf'at ({WIDTH / 2:.2f},{y:.2f}) {{\textbf{{{wp["id"]}}} {name(wp["title"], "title")}}};')
    out.append(r'\end{tikzpicture}')
    out.append(legend(plan, {wp['lead'] for wp in wps}))
    return '\n'.join(out) + '\n'


def map_data(plan):
    """Located participants grouped by coordinates, with their organisation types."""
    places = {}
    for partner in plan['participants']:
        if partner['location']:
            key = tuple(round(v, 4) for v in partner['location'])
            places.setdefault(key, []).append(partner)
    colours = palette(plan)
    return [{'location': list(key), 'town': next((p['town'] for p in group if p['town']), ''),
             'label': ' + '.join(f'{p["number"]}/{p["acronym"]}' for p in group),
             'acronyms': [p['acronym'] for p in group], 'colour': colours[group[0]['acronym']],
             'kind': group[0]['kind']}
            for key, group in sorted(places.items())]


KIND_MARKERS = {'Higher education': 'o', 'Research': 's', 'SME': 'D', 'Public body': '^', 'Other': 'h'}


def partner_map(plan, output):
    """Draw the map as PDF; return None when drawn, or the reason it was skipped."""
    places = map_data(plan)
    if not places:
        return 'no \\HEPartnerLocation is declared'
    stamp = output.with_suffix('.json')
    signature = hashlib.sha256(json.dumps(places, sort_keys=True).encode()).hexdigest()
    if output.exists() and stamp.exists() and stamp.read_text(encoding='utf-8') == signature:
        return None
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        import matplotlib.patches as patches
        import cartopy.crs as ccrs
        import cartopy.feature as cfeature
    except ImportError:
        return 'matplotlib and cartopy are not installed (requirements.txt)'
    lats = [p['location'][0] for p in places]
    lons = [p['location'][1] for p in places]
    centre = ((max(lats) + min(lats)) / 2, (max(lons) + min(lons)) / 2)
    # A frame of about 16:10 around the participants, with room for labels.
    shrink = math.cos(math.radians(centre[0]))
    half_lat = max(4.0, (max(lats) - min(lats)) / 2 + 2.0)
    half_lon = max((max(lons) - min(lons)) / 2 + 4.0, half_lat * 1.6 / shrink)
    half_lat = max(half_lat, half_lon * shrink / 1.6)
    span = half_lat
    extent = [centre[1] - half_lon, centre[1] + half_lon, centre[0] - half_lat, centre[0] + half_lat]
    matplotlib.rcParams.update({'font.family': 'serif', 'pdf.fonttype': 42, 'font.size': 9,
                                'font.serif': ['Times New Roman', 'Times', 'Nimbus Roman', 'DejaVu Serif']})
    figure = plt.figure(figsize=(WIDTH / 25.4, WIDTH / 25.4 * 0.62))
    axes = figure.add_subplot(1, 1, 1, projection=ccrs.LambertConformal(
        central_longitude=centre[1], central_latitude=centre[0], standard_parallels=(centre[0] - 10, centre[0] + 10)))
    data = ccrs.PlateCarree()
    axes.set_extent(extent, crs=data)
    try:
        for feature, style in ((cfeature.LAND, dict(facecolor='#f2f0eb')), (cfeature.OCEAN, dict(facecolor='#dbe8f3')),
                               (cfeature.COASTLINE, dict(linewidth=0.5, edgecolor='#777777')),
                               (cfeature.BORDERS, dict(linewidth=0.4, linestyle=':', edgecolor='#999999'))):
            axes.add_feature(feature.with_scale('50m'), zorder=1, **style)
        renderer = figure.canvas.get_renderer()
        markers = []
        for place in places:
            lat, lon = place['location']
            marker = axes.plot(lon, lat, KIND_MARKERS[place['kind']], color=place['colour'], markersize=9,
                               markeredgecolor='#333333', markeredgewidth=0.7, transform=data, zorder=5)[0]
            markers.append(marker)
        # Markers, then placed labels; a label's offset already clears its own marker.
        taken = [m.get_window_extent(renderer) for m in markers]
        for index, place in enumerate(places):
            lat, lon = place['location']
            text = place['label'] + (f' ({place["town"]})' if place['town'] else '')
            # ponytail: greedy first free position of eight around the marker; a solver if maps get crowded.
            for dx, dy, ha, va in ((6, 3, 'left', 'bottom'), (6, -3, 'left', 'top'), (-6, 3, 'right', 'bottom'),
                                   (-6, -3, 'right', 'top'), (0, 8, 'center', 'bottom'), (0, -8, 'center', 'top'),
                                   (12, 0, 'left', 'center'), (-12, 0, 'right', 'center')):
                label = axes.annotate(text, (lon, lat), xycoords=data._as_mpl_transform(axes), xytext=(dx, dy),
                                      textcoords='offset points', ha=ha, va=va, zorder=6, fontweight='bold',
                                      bbox=dict(boxstyle='round,pad=0.15', facecolor='white', edgecolor='none',
                                                alpha=0.75))
                box = label.get_window_extent(renderer).padded(2)  # room for the label background
                if not any(box.overlaps(other) for k, other in enumerate(taken) if k != index):
                    break
                label.remove()
            else:
                label = axes.annotate(text, (lon, lat), xycoords=data._as_mpl_transform(axes), xytext=(6, 3),
                                      textcoords='offset points', zorder=6, fontweight='bold')
                box = label.get_window_extent(renderer)
            taken.append(box)
        handles = [patches.Patch(facecolor=place['colour'], edgecolor='#333333', linewidth=0.5, label=acronym)
                   for place in sorted(places, key=lambda p: p['label']) for acronym in place['acronyms']]
        handles.sort(key=lambda h: [p['acronym'] for p in plan['participants']].index(h.get_label()))
        kinds = sorted({p['kind'] for p in places}, key=list(KIND_MARKERS).index)
        handles += [plt.Line2D([], [], marker=KIND_MARKERS[k], linestyle='', color='white', markeredgecolor='#333333',
                               markersize=7, label=k) for k in kinds]
        axes.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.5, -0.01), ncol=min(6, len(handles)),
                    frameon=False, handlelength=1.2, columnspacing=1.2)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.stem + f'.{os.getpid()}.pdf')
        figure.savefig(temporary, bbox_inches='tight', pad_inches=0.02)
        temporary.replace(output)
    except Exception as error:  # cartopy downloads coastlines on first use; offline it fails
        return f'cannot draw the map: {error}'
    finally:
        plt.close(figure)
    stamp.write_text(signature, encoding='utf-8')
    return None


def write(path, text):
    """Replace a file only when its content changes (parallel builds share the directory)."""
    if not path.exists() or path.read_text(encoding='utf-8') != text:
        temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
        temporary.write_text(text, encoding='utf-8')
        temporary.replace(path)


def generate(root, directory):
    """Write gantt-wps.tex, gantt-tasks.tex, pert-wps.tex and partner-map.pdf; return notes."""
    plan = work_plan.read(root)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for stem, draw in (('gantt-wps', gantt_wps), ('gantt-tasks', gantt_tasks), ('pert-wps', pert)):
        write(directory / f'{stem}.tex', draw(plan))
    reason = partner_map(plan, directory / 'partner-map.pdf')
    if reason:
        (directory / 'partner-map.pdf').unlink(missing_ok=True)
        return [f'Partner map skipped: {reason}']
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/work-plan-figures')
    args = parser.parse_args()
    try:
        notes = generate(args.root.resolve(), args.output)
    except (OSError, ValueError, UnicodeError) as error:
        print(f'Cannot draw the work plan: {error}', file=sys.stderr)
        return 2
    for note in notes:
        print('NOTE:', note)
    print(f'Wrote work-plan figures to {args.output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
