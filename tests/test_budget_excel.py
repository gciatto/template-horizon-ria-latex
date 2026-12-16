"""Detailed budgets must reach both PDFs without trusting Excel formula caches."""
from pathlib import Path
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from budget_excel import read_workbook, generate, table
from budget_workbook import load, new_workbook, resolve, address
from check_budget import check
from add_partner import add_partner

SHEET = '1-COORDINATOR'


class ExcelBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='he excel budget ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        partners = self.root / 'part-a/partners'
        partners.mkdir(parents=True)
        shutil.copy2(ROOT / 'part-a/partners/partner-1-COORDINATOR-admin-form.tex', partners)
        (partners / 'participants.tex').write_text(
            '\\input{part-a/partners/partner-1-COORDINATOR-admin-form.tex}\n', encoding='utf-8')
        shutil.copy2(ROOT / 'metadata.sty', self.root / 'metadata.sty')
        self.book = self.root / 'budget.xlsx'
        new_workbook([(1, 'COORDINATOR')]).save(self.book)

    def cell(self, book, key, row=0, column=0, sheet=SHEET):
        return resolve(book[sheet], key)[row][column]

    def edit(self, changes, sheet=SHEET):
        """Apply {(name, row, column) or 'EFFORT!B2'-style address: value}."""
        book = load(self.book)
        for target, value in changes.items():
            if isinstance(target, tuple):
                self.cell(book, *target, sheet=sheet).value = value
            else:
                name, ref = target.split('!')
                book[name][ref] = value
        book.save(self.book)

    def complete(self):
        changes = {('funding_rate',): 1, ('complete',): 'yes',
                   ('income_generated',): 0, ('financial_contributions',): 0, ('own_resources',): 0,
                   ('internally_invoiced',): 60,
                   ('staff_permanent', 0, 0): 'Researcher', ('staff_permanent', 0, 1): 1200,
                   ('staff_permanent', 0, 2): 1,
                   ('subcontracts', 0, 0): 'Service', ('subcontracts', 0, 1): 'WP1', ('subcontracts', 0, 2): 40,
                   ('equipment_items', 0, 0): 'Device', ('equipment_items', 0, 1): 'Laptop',
                   ('equipment_items', 0, 2): 60, ('equipment_items', 0, 3): 12,
                   ('equipment_items', 0, 4): 6, ('equipment_items', 0, 5): 1,
                   ('other_items', 1, 1): 50,
                   ('travel_items', 0, 1): 1, ('travel_items', 0, 2): 2, ('travel_items', 0, 3): 10}
        for index in range(12):
            changes[('effort', index, 1)] = 1 if index == 0 else 0
            changes[f'EFFORT!{chr(66 + index)}2'] = SHEET
        self.edit(changes)

    def test_blank_template_is_incomplete_not_zero(self):
        report = check(self.root, workbook=self.book)
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['totals'], {})
        self.assertTrue(report['incomplete'])
        self.assertTrue(check(self.root, strict=True, workbook=self.book)['errors'])

    def test_details_recompute_without_formula_caches(self):
        self.complete()
        report = check(self.root, strict=True, workbook=self.book)
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['totals']['personnel_eur'], '100.00')
        self.assertEqual(report['totals']['equipment_eur'], '30.00')
        self.assertEqual(report['totals']['indirect_eur'], '50.00')
        self.assertEqual(report['totals']['total_eligible_eur'], '350.00')
        self.assertEqual(report['totals']['requested_eu_eur'], '350.00')
        output = self.root / 'generated'
        generate(self.root, self.book, output)
        self.assertIn('350.00', (output / 'overall-budget.tex').read_text())
        self.assertIn(r'\HELeaderEffort{1}', (output / 'staff-effort.tex').read_text())

    def test_unchanged_budget_leaves_generated_files_untouched(self):
        # Editors watching these inputs would otherwise rebuild in an endless loop.
        self.complete()
        output = self.root / 'generated'
        generate(self.root, self.book, output)
        files = sorted(output.iterdir())
        for path in files:
            os.utime(path, ns=(0, 0))
        generate(self.root, self.book, output)
        self.assertEqual(sorted(output.iterdir()), files)
        self.assertEqual({path.name: path.stat().st_mtime_ns for path in files},
                         {path.name: 0 for path in files})

    def test_reference_rounding_of_personnel_and_equipment(self):
        self.complete()
        # 50000/12 per PM gives 4166.666..., rounded up to 4166.67; 3 PM -> 12500.01 -> 12500.
        self.edit({('staff_permanent', 0, 1): 50000, ('staff_permanent', 0, 2): 3, ('effort', 0, 1): 3,
                   ('equipment_items', 0, 2): 1000, ('equipment_items', 0, 3): 36,
                   ('equipment_items', 0, 4): 7, ('equipment_items', 0, 5): 0.5})
        totals = check(self.root, workbook=self.book)['totals']
        self.assertEqual(totals['personnel_eur'], '12500.00')
        self.assertEqual(totals['equipment_eur'], '97.00')  # 97.2222... -> whole euros

    def test_missing_effort_and_partial_detail_do_not_become_zero(self):
        self.complete()
        self.edit({('effort', 1, 1): None, ('equipment_items', 0, 5): None})
        report = check(self.root, workbook=self.book)
        self.assertNotIn('personnel_eur', report['totals'])
        self.assertNotIn('equipment_eur', report['totals'])
        self.assertTrue(report['incomplete'])
        generate(self.root, self.book, self.root / 'generated')
        self.assertIn(r'\HEPlaceholder{pending}',
                      (self.root / 'generated/staff-effort.tex').read_text())

    def test_inadmissible_inputs_fail(self):
        self.complete()
        for target, value in [(('staff_permanent', 0, 1), '=1+2'), (('subcontracts', 0, 2), -1),
                              (('other_items', 1, 1), 'NaN'), (('travel_items', 0, 3), 0.001),
                              (('travel_items', 0, 1), 1.5), (('equipment_items', 0, 3), 0),
                              (('equipment_items', 0, 5), 1.1), (('funding_rate',), 0.5),
                              (('action_type',), 'ERC')]:
            with self.subTest(target=target):
                original = self.cell(load(self.book), *target).value
                self.edit({target: value})
                with self.assertRaises(ValueError):
                    read_workbook(self.book, self.root)
                self.edit({target: original})

    def test_placeholder_descriptions_keep_rows_incomplete(self):
        self.complete()
        self.edit({('other_items', 7, 1): 10, ('travel_items', 5, 1): 1})
        report = check(self.root, workbook=self.book)
        self.assertNotIn('other_goods_works_services_eur', report['totals'])
        self.assertTrue(any('describe row' in item for item in report['incomplete']))

    def test_manifest_and_tex_conflicts_fail(self):
        self.edit({('participant',): '1-OTHER'})
        with self.assertRaisesRegex(ValueError, 'participant must read'):
            read_workbook(self.book, self.root)
        self.edit({('participant',): SHEET})
        self.complete()
        partner = self.root / 'part-a/partners/partner-1-COORDINATOR-admin-form.tex'
        partner.write_text(partner.read_text().replace(
            r'\AField{budget.personnel_eur}{}', r'\AField{budget.personnel_eur}{999}'))
        self.assertTrue(any('conflicts' in e for e in check(self.root, workbook=self.book)['errors']))

    def test_requested_contribution_defaults_to_maximum_or_literal(self):
        self.complete()
        self.edit({('requested',): 300})
        self.assertEqual(check(self.root, workbook=self.book)['totals']['requested_eu_eur'], '300.00')
        self.edit({('requested',): 400})
        self.assertTrue(any('exceeds' in e for e in check(self.root, workbook=self.book)['errors']))
        self.edit({('requested',): '=C17'})
        with self.assertRaisesRegex(ValueError, 'literal'):
            read_workbook(self.book, self.root)

    def test_purchase_share_and_cfs_notices(self):
        self.complete()
        notices = check(self.root, strict=True, workbook=self.book)['notices']
        self.assertTrue(any('3.1h' in notice for notice in notices))
        self.edit({('staff_permanent', 0, 1): 6000000, ('staff_permanent', 0, 2): 1})
        report = check(self.root, strict=True, workbook=self.book)
        self.assertEqual(report['errors'], [])
        self.assertFalse(any('3.1h' in notice for notice in report['notices']))
        self.assertTrue(any('CFS' in notice for notice in report['notices']))
        self.edit({('other_items', 0, 1): 2500})
        self.assertFalse(any('CFS' in n for n in check(self.root, workbook=self.book)['notices']))

    def test_lump_sum_requires_explicit_indirect_and_request(self):
        self.complete()
        self.edit({'TOTAL!B2': 'lump-sum'})
        with self.assertRaisesRegex(ValueError, 'funding'):
            read_workbook(self.book, self.root)
        indirect = address(load(self.book)[SHEET], 'indirect')
        with self.assertRaisesRegex(ValueError, indirect):
            read_workbook(self.book, self.root, funding='lump-sum')
        self.edit({('indirect',): 10, ('requested',): 400})
        report = check(self.root, strict=True, funding='lump-sum', workbook=self.book)
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['totals']['total_eligible_eur'], '310.00')
        self.assertNotIn('maximum_eu_for_eligible_eur', report['totals'])

    def test_add_partner_updates_all_summaries_using_pristine_inputs(self):
        self.complete()
        add_partner(35, 'LATE', root=self.root)
        add_partner(2, 'NEXT', root=self.root)
        book = load(self.book)
        self.assertEqual(self.cell(book, 'staff_permanent', 0, 1).value, 1200)
        self.assertEqual(book.sheetnames[3:6], [SHEET, '2-NEXT', '35-LATE'])
        for name in ('2-NEXT', '35-LATE'):
            self.assertIsNone(self.cell(book, 'staff_permanent', 0, 1, sheet=name).value)
            self.assertIsNone(self.cell(book, 'complete', sheet=name).value)
            self.assertIsNone(self.cell(book, 'effort', 0, 1, sheet=name).value)
            self.assertEqual(self.cell(book, 'participant', sheet=name).value, name)
        self.assertIn('35-LATE', book['TOTAL']['A10'].value)
        self.assertEqual(book['TOTAL']['C7'].value, '=SUM(C8:C10)')
        self.assertIn('35-LATE', book['EFFORT']['A6'].value)
        self.assertEqual(book['EFFORT']['B2'].value, SHEET)  # leaders survive the rebuild
        self.assertEqual(check(self.root, workbook=self.book)['errors'], [])

    def test_failed_workbook_save_does_not_leave_half_added_partner(self):
        from openpyxl.workbook.workbook import Workbook
        manifest = self.root / 'part-a/partners/participants.tex'
        before = manifest.read_bytes(), self.book.read_bytes()
        with patch.object(Workbook, 'save', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                add_partner(2, 'NEXT', root=self.root)
        self.assertEqual(before, (manifest.read_bytes(), self.book.read_bytes()))
        self.assertFalse((self.root / 'part-a/partners/partner-2-NEXT-admin-form.tex').exists())

    def test_fewer_wps_reach_new_partner_and_export(self):
        self.complete()
        self.edit({('effort', 11, 0): None, ('effort', 11, 1): None, 'EFFORT!M2': None})
        add_partner(2, 'NEXT', root=self.root)
        book = load(self.book)
        self.assertEqual(book['EFFORT']['L1'].value, 'WP11')
        self.assertEqual(book['EFFORT']['M1'].value, 'Total partner')
        self.assertIsNone(self.cell(book, 'effort', 11, 0, sheet='2-NEXT').value)
        self.assertEqual(read_workbook(self.book, self.root)['work_packages'][-1], 'WP11')
        self.assertIn(r'A\&B\_1', table(['Partner', 'WP1'], [['A&B_1', '1']], [None]))

    def test_effort_marks_entered_zeros_but_not_blanks(self):
        from budget_excel import cells
        _, body = cells(['Participant', 'WP1', 'WP2', 'WP3'], [['1 / A', '0', None, '0.0']], [None] * 3,
                        bold={(0, 0)}, zeros=True)
        self.assertEqual(body[0][1:], [r'\HELeaderEffort{\HEZeroEffort{0}}', r'\HEPlaceholder{pending}',
                                       r'\HEZeroEffort{0}'])
        _, body = cells(['Participant / EUR', 'Travel'], [['1 / A', '0']], [None], money=True)
        self.assertEqual(body[0][1], '0.00')  # money tables are not marked

    def test_wide_tables_carry_measurements_and_split_fallback(self):
        from budget_excel import fitted
        text = fitted(['Participant', 'WP1', 'Total PM'], [['1 / A&B', '2', '2']], ['2', '2'],
                      ['%split-panel'], bold={(0, 0)})
        self.assertTrue(text.startswith(r'\HEFitTable{3}{%'))
        for part in (r'\HEFitHead{3}{PM}', r'\HEFitCell{2}{\HELeaderEffort{2}}', r'\HEFitMin{A\&B}',
                     r'\textbf{Total} & 2 & 2 \\ \hline', '%split-panel'):
            self.assertIn(part, text)
        self.complete()
        generate(self.root, self.book, self.root / 'generated')
        effort = (self.root / 'generated/staff-effort.tex').read_text()
        self.assertEqual(effort.count(r'\HEFitTable{14}'), 1)  # all 12 WPs in one table
        self.assertEqual(effort.count(r'\begin{longtable}'), 3)  # 4-WP panels as fallback

    def test_effort_mismatch_and_unknown_leader_fail(self):
        self.complete()
        self.edit({('effort', 0, 1): 2})
        with self.assertRaisesRegex(ValueError, 'differs'):
            read_workbook(self.book, self.root)
        self.edit({('effort', 0, 1): 1, 'EFFORT!B2': '9-NOBODY'})
        with self.assertRaisesRegex(ValueError, 'leader'):
            read_workbook(self.book, self.root)

    def test_extra_categories_are_added_without_increasing_indirect_base(self):
        self.complete()
        self.edit({('financial_support',): 100, ('transnational_access',): 50,
                   ('virtual_access',): 20, ('pcp_ppi',): 10})
        report = check(self.root, strict=True, workbook=self.book)
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['totals']['total_eligible_eur'], '530.00')
        self.assertEqual(report['totals']['indirect_eur'], '50.00')

    def test_matching_tex_calculated_amount_is_accepted(self):
        self.complete()
        path = self.root / 'part-a/partners/partner-1-COORDINATOR-admin-form.tex'
        path.write_text(path.read_text().replace(
            r'\AField{budget.indirect_eur}{}', r'\AField{budget.indirect_eur}{50.00}'))
        self.assertEqual(check(self.root, workbook=self.book)['errors'], [])

    def test_new_lump_sum_partner_has_blank_indirect_input(self):
        self.complete()
        self.edit({'TOTAL!B2': 'lump-sum'})
        self.edit({('indirect',): 10, ('requested',): 310})
        add_partner(2, 'NEXT', root=self.root)
        self.assertIsNone(self.cell(load(self.book), 'indirect', sheet='2-NEXT').value)
        self.assertEqual(check(self.root, funding='lump-sum', workbook=self.book)['errors'], [])


if __name__ == '__main__':
    unittest.main()
