"""Reports, figures and the partner map are drawn from the work plan as read from TeX."""
import csv
import io
import sys
import unittest

from test_work_plan import PLAN, WP_A, WP_B, Project, ROOT

sys.path.insert(0, str(ROOT / 'scripts'))
import work_plan
import work_plan_figures as figures
from check_work_plan import check

WP_C = r"""
\begin{HEWorkPackage}{wp:c}{title={Gamma}, lead=PARTNER-3}
\begin{HETask}{task:c1}{title={Four}, lead=PARTNER-3, months={1-12}}
Text.
\end{HETask}
\end{HEWorkPackage}
"""


class LocationTests(unittest.TestCase):
    def test_locations_and_part_a_details_reach_the_participants(self):
        project = Project(self, plan=PLAN + r'\HEPartnerLocation{COORDINATOR}{44.49, 11.34}')
        project.partner(1, 'COORDINATOR', r'\AField{organisation.town}{}', r'\AField{organisation.town}{Bologna}')
        project.partner(1, 'COORDINATOR', r'\AField{organisation.higher_education}{unanswered}',
                        r'\AField{organisation.higher_education}{yes}')
        plan = work_plan.read(project.root)
        self.assertEqual(plan['issues'], [])
        coordinator = plan['participants'][0]
        self.assertEqual((coordinator['location'], coordinator['town'], coordinator['kind']),
                         ([44.49, 11.34], 'Bologna', 'Higher education'))
        self.assertIsNone(plan['participants'][1]['location'])
        self.assertEqual(plan['participants'][1]['kind'], 'Other')  # unanswered is not a type

    def test_bad_locations_are_reported(self):
        plan = work_plan.read(Project(self, plan=PLAN + r"""
\HEPartnerLocation{COORDINATOR}{95, 11}
\HEPartnerLocation{PARTNER-2}{Bologna, Italy}
\HEPartnerLocation{NOBODY}{1, 2}""").root)
        issues = '\n'.join(plan['issues'])
        self.assertIn('location of COORDINATOR', issues)
        self.assertIn('location of PARTNER-2', issues)
        self.assertIn("'NOBODY'", issues)
        self.assertEqual([p['location'] for p in plan['participants'][:2]], [None, None])

    def test_partners_missing_from_the_map_are_warned_about(self):
        report = check(Project(self, plan=PLAN + r'\HEPartnerLocation{COORDINATOR}{44.49, 11.34}').root)
        self.assertIn('PARTNER-2 has no \\HEPartnerLocation', '\n'.join(report['warnings']))
        report = check(Project(self).root)  # no map at all: nothing to warn about
        self.assertNotIn('HEPartnerLocation', '\n'.join(report['warnings']))


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.plan = work_plan.read(Project(self).root)

    def test_timeline_shows_pauses_revisions_and_milestones(self):
        lines = work_plan.timeline(self.plan).splitlines()
        month = {line.split(':')[0]: line for line in lines if line.startswith('M')}
        self.assertIn('T1.1 starts', month['M1'])
        self.assertIn('T1.1 pauses', month['M6'])
        self.assertIn('D1.1', month['M6'])
        self.assertIn('T1.1 resumes', month['M10'])
        self.assertIn("D1.1'", month['M12'])
        self.assertEqual(lines[lines.index(month['M12']) + 1], '### MS1: First (WP1, WP2)')

    def test_csv_has_one_row_per_item_and_blank_unknowns(self):
        rows = list(csv.DictReader(io.StringIO(work_plan.table_csv(self.plan))))
        self.assertEqual([r['id'] for r in rows], ['WP1', 'T1.1', 'T1.2', 'D1.1', 'WP2', 'T2.1', 'MS1'])
        self.assertEqual(rows[1]['participants'], 'COORDINATOR;PARTNER-2')
        self.assertNotIn('None', work_plan.table_csv(self.plan))

    def test_load_counts_group_leads_for_each_member(self):
        rows = {line.split(' | ')[0][2:]: line.split(' | ')[1:] for line in
                work_plan.load(self.plan).splitlines() if line.startswith('| ') and '/' in line}
        self.assertEqual(rows['1 / COORDINATOR'][:5], ['1', '1', '0', '1', '1'])
        self.assertEqual(rows['4 / PARTNER-4'][:5], ['1', '1', '0', '1', '1'])  # leads WP2 through DUO
        self.assertEqual(rows['2 / PARTNER-2'][-1].rstrip(' |'), str(9 + 6))  # task-months of T1.1 and T1.2


class FigureTests(unittest.TestCase):
    def test_gantt_marks_revisions_and_keeps_labels_inside(self):
        plan = work_plan.read(Project(self).root)
        last = figures.duration_of(plan)
        plan['work_packages'][0]['deliverables'][0]['updates'] = [last]
        drawing = figures.gantt_wps(plan)
        self.assertIn('{D1.1}', drawing)
        self.assertIn("{D1.1$'$}", drawing)
        self.assertIn('fill=white', drawing)          # a revision is an open marker
        self.assertIn('MS1', drawing)
        self.assertRegex(drawing, r"anchor=(south|north) east[^\n]*\{D1\.1\$'\$\}")

    def test_task_gantt_puts_deliverables_on_their_tasks(self):
        drawing = figures.gantt_tasks(work_plan.read(Project(self).root))
        task_line = drawing.index('T1.1 One')
        self.assertLess(task_line, drawing.index('{D1.1}'))
        self.assertLess(drawing.index('{D1.1}'), drawing.index('T1.2 Two'))

    def test_pert_links_dependent_work_packages_and_bands_the_rest(self):
        plan = work_plan.read(Project(self, plan=PLAN + r'\input{part-b/work-plan/wp-c}',
                                      files={'wp-a.tex': WP_A, 'wp-b.tex': WP_B, 'wp-c.tex': WP_C}).root)
        drawing = figures.pert(plan)
        self.assertIn(r'\draw[->,thick,black!65] (WP1.east) to[out=0,in=180] (WP2.west);', drawing)
        band = next(line for line in drawing.splitlines() if r'\textbf{WP3}' in line)
        self.assertIn('minimum width', band)
        self.assertNotIn('(WP3)', drawing)

    def test_each_leader_has_one_colour_in_every_figure(self):
        plan = work_plan.read(Project(self, plan=PLAN + r'\HEPartnerLocation{PARTNER-4}{48.1, 11.6}').root)
        colour = figures.colour_name(plan, 'PARTNER-4')
        hex_value = figures.palette(plan)['PARTNER-4']
        definition = rf'\definecolor{{{colour}}}{{HTML}}{{{hex_value[1:].upper()}}}'
        for drawing in (figures.gantt_wps(plan), figures.gantt_tasks(plan), figures.pert(plan)):
            self.assertIn(definition, drawing)
        self.assertIn(f'fill={colour}', figures.gantt_tasks(plan))   # T2.1 is led by PARTNER-4
        self.assertIn(f'fill={figures.colour_name(plan, "DUO")}', figures.pert(plan))  # WP2 is led by DUO
        self.assertEqual(figures.map_data(plan)[0]['colour'], hex_value)
        self.assertIn(r'DUO (PARTNER-4, PARTNER-5)', figures.pert(plan))  # legends name group members
        self.assertNotEqual(figures.colour_name(plan, 'PARTNER-4'), figures.colour_name(plan, 'PARTNER-5'))

    def test_names_go_inside_long_bars_and_beside_short_ones(self):
        plan = work_plan.read(Project(self).root)
        plan['project']['duration'] = 36
        task = plan['work_packages'][0]['tasks'][0]
        task['months'] = [[1, 30]]
        inside = next(line for line in figures.gantt_tasks(plan).splitlines() if '{T1.1 One}' in line)
        self.assertNotIn('fill=white', inside)
        task['title'] = 'A deliberately long task title that cannot fit'
        task['months'] = [[1, 3]]
        beside = next(line for line in figures.gantt_tasks(plan).splitlines() if 'deliberately long' in line)
        self.assertIn('anchor=west', beside)
        self.assertIn('fill=white', beside)
        task['months'] = [[33, 36]]
        beside = next(line for line in figures.gantt_tasks(plan).splitlines() if 'deliberately long' in line)
        self.assertIn('anchor=east', beside)

    def test_generate_writes_the_tikz_and_explains_a_missing_map(self):
        project = Project(self)
        notes = figures.generate(project.root, project.root / 'out')
        self.assertEqual(sorted(p.name for p in (project.root / 'out').iterdir()),
                         ['gantt-tasks.tex', 'gantt-wps.tex', 'pert-wps.tex'])
        self.assertEqual(notes, ['Partner map skipped: no \\HEPartnerLocation is declared'])


if __name__ == '__main__':
    unittest.main()
