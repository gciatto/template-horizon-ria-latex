#!/usr/bin/env python3
"""Draw the work plan: Gantt charts and a PERT chart as TikZ, and a partner map.

The TikZ files need no extra TeX package and use the document fonts. The map
needs matplotlib and cartopy (requirements-figures.txt); without them it is
skipped and Part B shows a visible placeholder instead.
"""
from __future__ import annotations

import argparse
import colorsys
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
CHUNK = 215.0      # mm of task rows per picture; longer task charts continue in another picture
BAR = 3.2          # mm
SLOT = 3.6         # mm for a row of deliverable labels above or below a bar


def colours(plan):
    """One hue per work package, shared by every chart."""
    count = max(1, len(plan['work_packages']))
    lines = []
    for index, wp in enumerate(plan['work_packages']):
        r, g, b = colorsys.hsv_to_rgb(index / count, 0.45, 0.92)
        lines.append(rf'\definecolor{{he{wp["id"]}}}{{rgb}}{{{r:.3f},{g:.3f},{b:.3f}}}')
    return lines


def lines_of(text, width, mm_per_char=1.95):
    """Estimated wrapped lines of \\small text in a box `width` mm wide."""
    return max(1, math.ceil(len(text) * mm_per_char / width))


def duration_of(plan):
    ends = [wp['end'] or 0 for wp in plan['work_packages']] + [m['month'] or 0 for m in plan['milestones']]
    return plan['project']['duration'] or max(ends + [12])


def name(value, fallback):
    return tex(value) if value else rf'\HEPlaceholder{{{fallback}}}'


class Gantt:
    def __init__(self, plan, label_width):
        self.plan = plan
        self.duration = duration_of(plan)
        self.label = label_width
        self.x0 = label_width + 2
        self.chart = WIDTH - self.x0

    def x(self, month):
        return self.x0 + self.chart * month / self.duration

    def header(self, bottom):
        """(grid drawn under the bars, axis and milestones drawn over them) from y=0 to `bottom`."""
        step = 3 if self.duration <= 48 else 6
        grid, out = [], []
        out.append(rf'\draw[black!60] ({self.x0:.2f},0) -- ({WIDTH:.2f},0);')
        for month in range(1, self.duration + 1):
            x = self.x(month)
            if month % 12 == 0 and month != self.duration:
                grid.append(rf'\draw[black!45] ({x:.2f},0) -- ({x:.2f},{bottom:.2f});')
            elif month % step == 0:
                grid.append(rf'\draw[black!12] ({x:.2f},0) -- ({x:.2f},{bottom:.2f});')
            if month % step == 0 or month == 1:
                text = rf'\textbf{{M{month}}}' if month % 12 == 0 else f'M{month}'
                out.append(rf'\node[anchor=south,inner sep=1pt,font=\footnotesize] at ({x - self.chart / self.duration / 2:.2f},0) {{{text}}};')
        out.append(rf'\draw[black!60] ({self.x0:.2f},0) rectangle ({WIDTH:.2f},{bottom:.2f});')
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
            out.append(rf'\draw[red!75!black,dashed,thick] ({x:.2f},0) -- ({x:.2f},{bottom:.2f});')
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
            left = min(max(x - width / 2, self.x0), WIDTH - width)
            align = ' west' if left > x - width / 2 else ' east' if left < x - width / 2 else ''
            side = 'above' if left > ends['above'] else 'below' if left > ends['below'] else 'above'
            ends[side] = left + width
            placed.append((x, label, side, all(update for _, update in events[month]), align))
        row['placed'] = placed
        row['above'] = any(p[2] == 'above' for p in placed)
        row['below'] = any(p[2] == 'below' for p in placed)

    def draw(self, rows):
        """One tikzpicture per chunk of rows; rows carry label, segments, colour, events."""
        pictures, chunk, used = [], [], 0.0
        for row in rows:
            self.events(row, row.get('events', {}))
            text_height = lines_of(row['plain'], self.label) * 4.1 + 1.4
            row['height'] = max(text_height, BAR + 1.6 + SLOT * (row['above'] + row['below']))
            if chunk and used + row['height'] > CHUNK and row.get('starts_group'):
                pictures.append(chunk)
                chunk, used = [], 0.0
            chunk.append(row)
            used += row['height']
        if chunk:
            pictures.append(chunk)
        output = ['% Generated by scripts/work_plan_figures.py from part-b/work-plan/; do not edit.']
        for chunk in pictures:
            out = [r'\begin{tikzpicture}[x=1mm,y=1mm]', *colours(self.plan)]
            y = 0.0
            body = []
            for row in chunk:
                top = y
                y -= row['height']
                bar = top - SLOT * row['above'] - (row['height'] - SLOT * (row['above'] + row['below']) - BAR) / 2 - BAR / 2
                if row.get('starts_group'):
                    body.append(rf'\draw[black!30] ({0:.2f},{top:.2f}) -- ({WIDTH:.2f},{top:.2f});')
                body.append(rf'\node[anchor=west,text width={self.label - 1:.1f}mm,align=left,inner sep=0pt,'
                            rf'font=\small] at (0,{(top + y) / 2:.2f}) {{{row["label"]}}};')
                for start, end in row['segments']:
                    body.append(rf'\filldraw[fill={row["fill"]},draw={row["colour"]}!70!black] '
                                rf'({self.x(start - 1):.2f},{bar - BAR / 2 * row["thickness"]:.2f}) rectangle '
                                rf'({self.x(end):.2f},{bar + BAR / 2 * row["thickness"]:.2f});')
                for x, label, side, update, align in row['placed']:
                    fill = 'white' if update else 'black'
                    body.append(rf'\filldraw[fill={fill},draw=black] ({x:.2f},{bar:.2f}) circle (0.8);')
                    offset, anchor = ((BAR / 2 + 0.4, 'south') if side == 'above' else (-BAR / 2 - 0.4, 'north'))
                    body.append(rf'\node[anchor={anchor}{align},inner sep=0.5pt,font=\footnotesize] '
                                rf'at ({x:.2f},{bar + offset:.2f}) {{{label}}};')
            grid, overlay = self.header(y)
            out += grid + body + overlay + [r'\end{tikzpicture}']
            output.append('\\par\\noindent\n' + '\n'.join(out))
        output.append(r"\par\noindent{\footnotesize Deliverables: $\bullet$ first version, $\circ$ revision "
                      r"(D1.1$'$, D1.1$''$, \ldots); dashed lines: milestones.}")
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


def gantt_wps(plan):
    chart = Gantt(plan, 50)
    rows = []
    for wp in plan['work_packages']:
        plain = f'{wp["id"]} {wp["title"] or "[title]"} ({wp["lead"] or "[lead]"})'
        segments = [[wp['start'], wp['end']]] if wp['start'] else []
        rows.append({'label': rf'\textbf{{{wp["id"]}}} {name(wp["title"], "title")} '
                              rf'\textit{{({name(wp["lead"], "lead")})}}',
                     'plain': plain, 'segments': segments, 'colour': f'he{wp["id"]}', 'fill': f'he{wp["id"]}',
                     'thickness': 1, 'events': deliverable_events(wp['deliverables'])})
    return chart.draw(rows)


def gantt_tasks(plan):
    chart = Gantt(plan, 60)
    rows = []
    for wp in plan['work_packages']:
        colour = f'he{wp["id"]}'
        header = {'label': rf'\textbf{{{wp["id"]} {name(wp["title"], "title")}}}',
                  'plain': f'{wp["id"]} {wp["title"] or "[title]"}', 'colour': colour, 'fill': f'{colour}!35',
                  'segments': [[wp['start'], wp['end']]] if wp['start'] else [], 'thickness': 0.6,
                  'events': {}, 'starts_group': True}
        rows.append(header)
        task_rows = {}
        for task in wp['tasks']:
            task_rows[task['id']] = {'label': rf'{task["id"]} {name(task["title"], "title")}',
                                     'plain': f'{task["id"]} {task["title"] or "[title]"}', 'colour': colour,
                                     'fill': colour, 'segments': task['months'], 'thickness': 1, 'events': {}}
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
    return chart.draw(rows)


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
    out = ['% Generated by scripts/work_plan_figures.py from part-b/work-plan/; do not edit.',
           r'\par\noindent', r'\begin{tikzpicture}[x=1mm,y=1mm,>=stealth]', *colours(plan)]
    for n, (x, y) in position.items():
        out.append(rf'\node[draw={"he" + n}!70!black,fill={"he" + n}!35,rounded corners=2pt,align=center,'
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
            out.append(rf'\node[draw=he{wp["id"]}!70!black,fill=he{wp["id"]}!35,rounded corners=2pt,'
                       rf'minimum width={WIDTH - 1:.1f}mm,minimum height=8mm,inner sep=1.5pt,font=\small] '
                       rf'at ({WIDTH / 2:.2f},{y:.2f}) {{\textbf{{{wp["id"]}}} {name(wp["title"], "title")}}};')
    out.append(r'\end{tikzpicture}')
    return '\n'.join(out) + '\n'


def map_data(plan):
    """Located participants grouped by coordinates, with their organisation types."""
    places = {}
    for partner in plan['participants']:
        if partner['location']:
            key = tuple(round(v, 4) for v in partner['location'])
            places.setdefault(key, []).append(partner)
    return [{'location': list(key), 'town': next((p['town'] for p in group if p['town']), ''),
             'label': ' + '.join(f'{p["number"]}/{p["acronym"]}' for p in group),
             'kinds': sorted({p['kind'] for p in group}), 'coordinator': any(p['role'] == 'coordinator' for p in group)}
            for key, group in sorted(places.items())]


KIND_COLOURS = {'Higher education': '#4363d8', 'Research': '#3cb44b', 'SME': '#911eb4',
                'Public body': '#f58231', 'Other': '#808080'}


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
        return 'matplotlib and cartopy are not installed (requirements-figures.txt)'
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
            colour = KIND_COLOURS.get(place['kinds'][0], '#808080') if len(place['kinds']) == 1 else '#555555'
            marker = axes.plot(lon, lat, '*' if place['coordinator'] else 'o', color=colour,
                               markersize=11 if place['coordinator'] else 8, markeredgecolor='white',
                               markeredgewidth=0.7, transform=data, zorder=5)[0]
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
        kinds = sorted({k for p in places for k in p['kinds']}, key=list(KIND_COLOURS).index)
        handles = [patches.Patch(facecolor=KIND_COLOURS[k], label=k) for k in kinds]
        handles.append(plt.Line2D([], [], marker='*', linestyle='', color='#333333', markersize=9, label='Coordinator'))
        axes.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.5, -0.01), ncol=len(handles),
                    frameon=False, handlelength=1.2)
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
