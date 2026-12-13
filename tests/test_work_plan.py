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


if __name__ == '__main__':
    unittest.main()
