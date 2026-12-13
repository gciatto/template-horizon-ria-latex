"""Compile a small work plan in both table layouts and read the rendered text."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ('latexmk', 'pdflatex', 'pdftotext')
MISSING = [name for name in TOOLS if shutil.which(name) is None]
EVERYONE = ', '.join(f'PARTNER-{n}' for n in range(2, 11))
PLAN = r"""
\begin{HEWorkPackage}{wp:a}{title={Alpha}, lead=COORDINATOR, objectives={Aims.}, description={INTROPROBE}}
\begin{HETask}{task:a1}{title={Everyone}, lead=COORDINATOR, participants={%s}, months={1-6, 10-12}}
Body.
\end{HETask}
\begin{HETask}{task:a2}{title={Few}, lead=PARTNER-2, participants={PARTNER-3}, months={M4-M9}, after={task:a1}}
Body.
\end{HETask}
\HEDeliverable{del:a1}{title={First}, description={One}, lead=PARTNER-2, type=R, dissemination=PU, month=3, updates={12}, tasks={task:a1}}
\HEDeliverable{del:a2}{title={Second}, description={Two}, lead=PARTNER-2, type=R, dissemination=PU, month=4, tasks={task:a1}}
\HEDeliverable{del:a3}{title={Third}, description={Three}, lead=PARTNER-2, type=R, dissemination=PU, month=5, tasks={task:a2}}
\end{HEWorkPackage}
\begin{HEWorkPackage}{wp:b}{title={Beta}, lead=PARTNER-3}
\begin{HETask}{task:b1}{title={Bee}, lead=PARTNER-3, months={7-14}}
Body.
\end{HETask}
\HEDeliverable{del:b1}{title={Late}, description={Four}, lead=PARTNER-3, type=R, dissemination=PU, month=14, tasks={task:b1}}
\end{HEWorkPackage}
\begin{HEWorkPackage}{wp:c}{title={Gamma}, lead=PARTNER-4}
\begin{HETask}{task:c1}{title={Sea}, lead=PARTNER-4, months={1-14}}
Body.
\end{HETask}
\end{HEWorkPackage}
\HEMilestone{ms:one}{title={Start}, wps={wp:a, wp:b, wp:c}, month=6, verification={Accepted}}
\HEMilestone{ms:two}{title={End}, wps={wp:a, wp:b}, month=14, verification={Done.}}
\HERisk{risk:one}{title={Slip}, wps={wp:c, wp:a, wp:b}, likelihood=Low, severity=High,
  description={\HEPlaceholder{Cause.}}, mitigation={Buffer}}
""" % EVERYONE
DOCUMENT = r"""\documentclass[a4paper,11pt]{article}
\usepackage[final]{he-ria26}
\usepackage{he-admin26}
\usepackage{he-workplan26}
\usepackage{metadata}
LAYOUT
\begin{document}
\HETableTitle[NOTEPROBE]{9.9}{TITLEPROBE}
\HEWorkPackageTable
\HEWorkPackageDescriptions
\HEDeliverableTable
\HEMilestoneTable
\HERiskTable
\end{document}
"""


def flat(text):
    return re.sub(r'\s+', ' ', text)


@unittest.skipIf(MISSING, 'Missing LaTeX integration tools: ' + ', '.join(MISSING))
class WorkPlanLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='he-work-plan-layout-')
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        for pattern in ('*.sty', '*.def'):
            for path in ROOT.glob(pattern):
                shutil.copy2(path, root / path.name)
        shutil.copy2(ROOT / '.latexmkrc', root / '.latexmkrc')
        shutil.copytree(ROOT / 'part-a/partners', root / 'part-a/partners')
        (root / 'part-b/work-plan').mkdir(parents=True)
        (root / 'part-b/work-plan/work-plan.tex').write_text(PLAN)
        cls.text = {}
        for layout in ('compact', 'official'):
            name = f'plan-{layout}'
            (root / f'{name}.tex').write_text(DOCUMENT.replace('LAYOUT', rf'\HEWorkPlanLayout{{{layout}}}'))
            result = subprocess.run(['latexmk', '-pdf', '-interaction=nonstopmode', '-halt-on-error',
                                     f'-outdir=build/{name}', f'{name}.tex'],
                                    cwd=root, capture_output=True, text=True, timeout=180)
            if result.returncode:
                raise AssertionError((result.stdout + result.stderr)[-10000:])
            pdf = root / 'build' / name / f'{name}.pdf'
            cls.text[layout] = flat(subprocess.check_output(['pdftotext', '-raw', str(pdf), '-'], text=True))

    def test_compact_work_packages_show_leader_and_duration(self):
        text = self.text['compact']
        self.assertIn('Duration', text)
        self.assertRegex(text, r'1 Alpha 1/COORDINATOR .*? 12 1 12')   # PM placeholder, 12 months, 1-12
        self.assertNotIn('Lead participant No.', text)

    def test_compact_tasks_name_everyone_as_all(self):
        text = self.text['compact']
        self.assertIn('Description of work. INTROPROBE', text)
        self.assertIn('Task T1.1: Everyone (M1–M6, M10–M12) Leader: COORDINATOR, Participants: ALL.', text)
        self.assertIn('Task T1.2: Few (M4–M9) Leader: PARTNER-2, Participants: PARTNER-3; after: T1.1.', text)

    def test_compact_deliverables_have_updates_and_a_remark(self):
        text = self.text['compact']
        self.assertIn('Remark:', text)
        self.assertRegex(text, r'D1\.1 R PU PARTNER-2 M3 M12 First: One')
        self.assertRegex(text, r'D1\.2 R PU PARTNER-2 M4 — Second: Two')

    def test_compact_milestones_list_what_was_delivered_since_the_previous_one(self):
        text = self.text['compact']
        self.assertIn('MS1: Start 1–3 M6 Accepted. Delivered: D1.1–3.', text)
        self.assertIn('MS2: End 1, 2 M14 Done. Delivered: D2.1; updated: D1.1.', text)

    def test_risks_have_two_rows_in_compact_and_three_columns_in_official(self):
        self.assertIn('R1: Slip 1–3 Low High [Cause.] Mitigation: Buffer', self.text['compact'])
        self.assertIn('R1: Slip. [Cause.] (Low; High) WP3, WP1, WP2 Buffer', self.text['official'])

    def test_table_titles_take_a_note(self):
        self.assertRegex(self.text['compact'], r'Table 9\.9: TITLEPROBE \(NOTEPROBE\)')

    def test_official_layout_keeps_the_v5_1_columns(self):
        text = self.text['official']
        for header in ('Lead participant short name', 'Short description',
                       'Means of verification'):
            self.assertIn(header, text)
        self.assertNotIn('Delivered:', text)
        self.assertNotIn('Participants: ALL', text)


if __name__ == '__main__':
    unittest.main()
