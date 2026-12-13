"""The work plan is read from TeX once and every derived view agrees with it."""
from pathlib import Path
import json
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import work_plan
from check_work_plan import check
from budget_excel import read_workbook
from budget_workbook import apply_work_packages, load, new_workbook, resolve, summary

PLAN = r"""
\HEPartnerGroup{DUO}{PARTNER-4, PARTNER-5}
\input{part-b/work-plan/wp-a.tex}
\input{part-b/work-plan/wp-b}
\HEMilestone{ms:one}{title={First}, wps={wp:a, wp:b}, month=M12, verification={\ref{del:a} accepted}}
"""
WP_A = r"""
\begin{HEWorkPackage}{wp:a}{title={Alpha}, lead=COORDINATOR, objectives={Do \emph{this}.}}
\begin{HETask}{task:a1}{title={One}, lead=COORDINATOR, participants={PARTNER-2}, months={1-6, 10-12}}
Real text.
\end{HETask}
% \begin{HETask}{task:commented}{title={Ignored}}
\begin{HETask}{task:a2}{title={Two}, lead=PARTNER-2, months={M4-M9}, after={task:a1}}
\HEPlaceholder{Describe.}
\end{HETask}
\HEDeliverable{del:a}{title={Report}, description={See \ref{task:a2}}, lead=PARTNER-2,
  type=R, dissemination=PU, month=6, updates={12}, tasks={task:a1}}
\end{HEWorkPackage}
"""
WP_B = r"""
\begin{HEWorkPackage}{wp:b}{title={Beta}, lead=DUO}
\begin{HETask}{task:b1}{title={Three}, lead=PARTNER-4, participants={DUO}, months={8-20}, after={task:a2}}
Text.
\end{HETask}
\end{HEWorkPackage}
"""


class Project:
    """A temporary project with the template's partners and a given work plan."""

    def __init__(self, test, plan=PLAN, files=None):
        temp = tempfile.TemporaryDirectory(prefix='he work plan ')
        test.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        shutil.copytree(ROOT / 'part-a/partners', self.root / 'part-a/partners')
        shutil.copy2(ROOT / 'metadata.sty', self.root)
        self.write('work-plan.tex', plan)
        for name, text in (files if files is not None else {'wp-a.tex': WP_A, 'wp-b.tex': WP_B}).items():
            self.write(name, text)

    def write(self, name, text):
        path = self.root / 'part-b/work-plan' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def partner(self, number, acronym, old, new):
        path = self.root / f'part-a/partners/partner-{number}-{acronym}-admin-form.tex'
        text = path.read_text(encoding='utf-8')
        self_text = text.replace(old, new, 1)
        assert self_text != text, old
        path.write_text(self_text, encoding='utf-8')


class ReadTests(unittest.TestCase):
    def test_identifiers_follow_document_order_and_spans_are_inferred(self):
        plan = work_plan.read(Project(self).root)
        self.assertEqual(plan['issues'], [])
        a, b = plan['work_packages']
        self.assertEqual((a['id'], b['id']), ('WP1', 'WP2'))
        self.assertEqual([t['id'] for t in a['tasks']], ['T1.1', 'T1.2'])  # commented task ignored
        self.assertEqual((a['start'], a['end']), (1, 12))
        self.assertEqual(a['tasks'][0]['months'], [[1, 6], [10, 12]])
        self.assertEqual(a['tasks'][1]['months'], [[4, 9]])
        self.assertEqual(a['tasks'][1]['after'], ['T1.1'])
        self.assertEqual(b['tasks'][0]['after'], ['T1.2'])
        self.assertEqual(a['objectives'], 'Do this.')
        self.assertEqual(a['tasks'][0]['description'], 'Real text.')
        self.assertIsNone(a['tasks'][1]['description'])  # a placeholder is not a description

    def test_leaders_take_part_and_references_resolve(self):
        plan = work_plan.read(Project(self).root)
        a, b = plan['work_packages']
        self.assertEqual(a['tasks'][1]['participants'], ['PARTNER-2'])
        self.assertEqual(a['participants'], ['COORDINATOR', 'PARTNER-2'])
        self.assertEqual(b['participants'], ['DUO', 'PARTNER-4'])
        deliverable = a['deliverables'][0]
        self.assertEqual((deliverable['id'], deliverable['month'], deliverable['updates']), ('D1.1', 6, [12]))
        self.assertEqual(deliverable['description'], 'See T1.2')
        milestone = plan['milestones'][0]
        self.assertEqual((milestone['id'], milestone['wps'], milestone['month']), ('MS1', ['WP1', 'WP2'], 12))
        self.assertEqual(milestone['verification'], 'D1.1 accepted')

    def test_groups_and_affiliated_entities_form_entities(self):
        project = Project(self)
        project.partner(3, 'PARTNER-3', r'\AField{participant.role}{partner}', r'\AField{participant.role}{affiliated}')
        project.partner(3, 'PARTNER-3', r'\AField{link.participant_number}{}', r'\AField{link.participant_number}{2}')
        names, entity = work_plan.entities(work_plan.read(project.root))
        self.assertEqual(names['DUO'], {'PARTNER-4', 'PARTNER-5'})
        self.assertEqual(entity['PARTNER-4'], {'PARTNER-4', 'PARTNER-5'})
        self.assertEqual(entity['PARTNER-3'], {'PARTNER-2', 'PARTNER-3'})
        self.assertEqual(entity['COORDINATOR'], {'COORDINATOR'})

    def test_budget_layout_names_one_leader_sheet_per_work_package(self):
        wps, leaders = work_plan.budget_layout(work_plan.read(Project(self).root))
        self.assertEqual(wps, ['WP1', 'WP2'])
        self.assertEqual(leaders, {'WP1': '1-COORDINATOR', 'WP2': '4-PARTNER-4'})  # first group member

    def test_item_problems_are_reported_with_locations(self):
        bad = WP_A.replace('months={M4-M9}', 'months={four}').replace('after={task:a1}', 'after={task:none}')
        bad = bad.replace('type=R,', 'type=R, colour=red,')
        plan = work_plan.read(Project(self, files={'wp-a.tex': bad, 'wp-b.tex': WP_B}).root)
        text = '\n'.join(plan['issues'])
        self.assertIn('wp-a.tex:7: months: invalid month range', text)
        self.assertIn("'task:none' is not a task label", text)
        self.assertIn("deliverable does not use key 'colour'", text)

    def test_misplaced_items_stop_reading(self):
        for text, message in [(r'\begin{HETask}{t}{title=x}\end{HETask}', 'directly inside a work package'),
                              (WP_A.replace(r'\end{HEWorkPackage}', ''), 'is not closed'),
                              (WP_A + r'\HEDeliverable{d}{title=x}', 'directly inside a work package')]:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    work_plan.read(Project(self, files={'wp-a.tex': text, 'wp-b.tex': WP_B}).root)

    def test_yaml_round_trips(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('PyYAML is not installed; the writer itself needs only the standard library')
        data = work_plan.public(work_plan.read(ROOT))
        self.assertEqual(yaml.safe_load(work_plan.yaml(data)), json.loads(json.dumps(data)))
        for value in ('yes', 'a: b', '[x]', 'x #y', '12', '', 'Line\nbreak', 'naïve'):
            self.assertEqual(yaml.safe_load(work_plan.yaml({'k': value})), {'k': value})


PARTNERS = [(1, 'COORDINATOR')] + [(n, f'PARTNER-{n}') for n in range(2, 11)]


class CheckTests(unittest.TestCase):
    def messages(self, report, kind='errors'):
        return '\n'.join(report[kind])

    def test_sample_plan_and_budget_agree(self):
        report = check(ROOT, workbook=ROOT / 'budget.xlsx')
        self.assertEqual(report['errors'], [])
        self.assertTrue(report['effort_checked'])

    def test_structure_errors(self):
        bad = WP_A.replace('participants={PARTNER-2}', 'participants={PARTNER-2, NOBODY}')
        bad = bad.replace('months={1-6, 10-12}', 'months={1-6, 5-40}').replace('type=R', 'type=REPORT')
        bad = bad.replace(r'\end{HEWorkPackage}', r'\HEDeliverable{del:late}{title=Late, lead=PARTNER-2, type=R,'
                          r' dissemination=PU, month=20, tasks={task:a2}, description=x}' + '\n' + r'\end{HEWorkPackage}')
        b = WP_B.replace('after={task:a2}', 'after={task:b1}')
        report = check(Project(self, files={'wp-a.tex': bad, 'wp-b.tex': b}).root)
        errors = self.messages(report)
        self.assertIn("participant 'NOBODY' is neither", errors)
        self.assertIn('T1.1 end month 40 is outside months 1-36', errors)
        self.assertIn('T1.1 periods overlap', errors)
        self.assertIn("type 'REPORT' is not one of", errors)
        self.assertIn('dependency cycle T2.1 -> T2.1', errors)
        warnings = self.messages(report, 'warnings')
        self.assertIn('D1.2 is due in month 20, outside its producing tasks', warnings)
        self.assertIn('No data management plan (type DMP) is due by month 6', warnings)
        self.assertIn('PARTNER-3 takes part in no task', warnings)

    def test_risks_are_numbered_checked_and_exported(self):
        risks = PLAN + r"""
\HERisk{risk:one}{title={Late data}, wps={wp:b, wp:a}, likelihood=Medium, severity=Huge,
  description={See \ref{ms:one}}}
\HERisk{risk:two}{title={Other}, wps={wp:none}, likelihood=Low, severity=High, description=x, mitigation=y}
"""
        root = Project(self, plan=risks).root
        plan = work_plan.read(root)
        one, two = plan['risks']
        self.assertEqual((one['id'], one['wps'], one['description']), ('R1', ['WP2', 'WP1'], 'See MS1'))
        self.assertEqual(plan['labels']['risk:two'], 'R2')
        self.assertIn('risk,R1,WP2;WP1,Late data', work_plan.table_csv(plan))
        self.assertIn('severity: High', work_plan.yaml(work_plan.public(plan)))
        report = check(root)
        self.assertIn("R1 severity 'Huge' is not one of Low, Medium, High", self.messages(report))
        self.assertIn("'wp:none' is not a work package label", self.messages(report))
        self.assertIn('R1 mitigation measures is missing', self.messages(report, 'incomplete'))
        self.assertIn('no critical risks', self.messages(check(Project(self).root), 'incomplete'))
        with self.assertRaisesRegex(ValueError, 'risks belong outside work packages'):
            work_plan.read(Project(self, files={'wp-a.tex': WP_A.replace(
                r'\end{HEWorkPackage}', r'\HERisk{r}{title=x}\end{HEWorkPackage}'), 'wp-b.tex': WP_B}).root)

    def test_missing_information_fails_only_when_strict(self):
        root = Project(self).root
        draft, strict = check(root), check(root, strict=True)
        self.assertIn('T1.2 description is missing', self.messages(draft, 'incomplete'))
        self.assertNotIn('T1.2 description is missing', self.messages(draft))
        self.assertIn('T1.2 description is missing', self.messages(strict))

    def test_tex_only_budget_skips_the_effort_check_visibly(self):
        report = check(Project(self).root)
        self.assertFalse(report['effort_checked'])
        self.assertIn('Effort cross-check skipped', self.messages(report, 'notices'))


class EffortTests(unittest.TestCase):
    """WP1 involves COORDINATOR and PARTNER-2; WP2 involves the DUO group (PARTNER-4, PARTNER-5)."""

    def setUp(self):
        self.root = Project(self).root
        self.book = self.root / 'budget.xlsx'
        new_workbook(PARTNERS, ['WP1', 'WP2'], leaders={'WP1': '1-COORDINATOR', 'WP2': '4-PARTNER-4'}).save(self.book)
        # Everyone outside the plan has explicit zeros; involved partners have effort.
        self.effort({acronym: (0, 0) for _, acronym in PARTNERS} |
                    {'COORDINATOR': (5, 0), 'PARTNER-2': (3, 0), 'PARTNER-4': (0, 2), 'PARTNER-5': (0, 1)})

    def effort(self, values):
        book = load(self.book)
        for number, acronym in PARTNERS:
            if acronym in values:
                rows = resolve(book[f'{number}-{acronym}'], 'effort')
                for index, value in enumerate(values[acronym]):
                    rows[index][1].value = value
        book.save(self.book)

    def check(self, **options):
        return check(self.root, workbook=self.book, **options)

    def test_consistent_effort_passes(self):
        self.assertEqual(self.check()['errors'], [])

    def test_effort_without_participation_fails(self):
        self.effort({'PARTNER-3': (2, 0)})
        self.assertIn('PARTNER-3: 2 PM in WP1, but takes part in none of its tasks and does not lead it',
                      self.messages(self.check()))

    def test_participation_without_effort_fails(self):
        self.effort({'PARTNER-2': (0, 0)})
        self.assertIn('PARTNER-2: takes part in WP1 (T1.1, T1.2) but has 0 PM there', self.messages(self.check()))

    def test_blank_effort_is_incomplete_until_strict(self):
        self.effort({'PARTNER-2': (None, 0)})
        draft = self.check()
        self.assertEqual(draft['errors'], [])
        self.assertIn('PARTNER-2: person-months for WP1 are not entered', self.messages(draft, 'incomplete'))
        self.assertIn('PARTNER-2: person-months for WP1 are not entered', self.messages(self.check(strict=True)))

    def test_group_members_are_summed(self):
        self.effort({'PARTNER-4': (0, 0), 'PARTNER-5': (0, 3)})  # one member carries the group's effort
        self.assertEqual(self.check()['errors'], [])
        self.effort({'PARTNER-5': (1, 3)})
        self.assertIn('PARTNER-4+PARTNER-5: 1 PM in WP1', self.messages(self.check()))

    def test_work_packages_and_leaders_must_match_the_plan(self):
        book = load(self.book)
        book['EFFORT']['B2'] = '2-PARTNER-2'
        book.save(self.book)
        self.assertIn('WP1: the EFFORT sheet names PARTNER-2 as leader, the work plan COORDINATOR; run make budget-sync',
                      self.messages(self.check()))
        book = load(self.book)
        apply_work_packages(book, ['WP1', 'WP2', 'WP3'])
        summary(book)
        book.save(self.book)
        self.assertIn('differ from the work plan (WP1, WP2); run make budget-sync', self.messages(self.check()))

    def messages(self, report, kind='errors'):
        return '\n'.join(report[kind])


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.root = Project(self).root
        self.book = self.root / 'budget.xlsx'
        new_workbook(PARTNERS).save(self.book)

    def test_sync_writes_work_packages_and_leaders(self):
        wps, leaders = work_plan.budget_layout(work_plan.read(self.root))
        book = load(self.book)
        apply_work_packages(book, wps)
        summary(book, leaders)
        book.save(self.book)
        data = read_workbook(self.book, self.root)
        self.assertEqual(data['work_packages'], ['WP1', 'WP2'])
        self.assertEqual(data['leaders'], {'WP1': '1', 'WP2': '4'})

    def test_sync_keeps_person_months_it_cannot_place(self):
        book = load(self.book)
        resolve(book['3-PARTNER-3'], 'effort')[5][1].value = 2  # WP6 of the default twelve
        with self.assertRaisesRegex(ValueError, r'3-PARTNER-3!G13: person-months for WP6'):
            apply_work_packages(book, ['WP1', 'WP2'])


if __name__ == '__main__':
    unittest.main()
