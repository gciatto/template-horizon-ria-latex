# Work plan

The work plan is written once, in `part-b/work-plan/`, and everything else
derives from it: Part B tables 3.1a–3.1d, the work packages and leaders of
`budget.xlsx`, the effort cross-check and `build/work-plan.yaml`.

## Files

| File | Content |
| --- | --- |
| `part-b/work-plan/work-plan.tex` | Ordered manifest: partner groups and one `\input` per file below |
| `part-b/work-plan/wp-*.tex` | One work package each, with its tasks and deliverables |
| `part-b/work-plan/milestones.tex` | Milestones |
| `he-workplan26.sty` | Presentation: collection pass, numbering, tables |
| `scripts/work_plan.py` | Reader shared by the checks, the budget sync and the YAML export |
| `scripts/check_work_plan.py` | Consistency checks and the effort cross-check |

One file per work package lets each leader edit their own file. Add a work
package by creating a file and listing it in the manifest; its position there
sets its number.

## Syntax

```tex
\begin{HEWorkPackage}{wp:mgmt}{title={Project management}, lead=COORDINATOR,
    objectives={...}}
\begin{HETask}{task:dmp}{title={Data management}, lead=PARTNER-2,
    participants={COORDINATOR, PARTNER-3}, months={1-6, 18-24}, after={task:req}}
Task description: activities, quantified work, who performs it.
\end{HETask}
\HEDeliverable{del:dmp}{title={Data management plan}, description={...},
    lead=PARTNER-2, type=DMP, dissemination=PU, month=6, updates={18, 36},
    tasks={task:dmp}}
\end{HEWorkPackage}

\HEMilestone{ms:setup}{title={...}, wps={wp:mgmt}, month=6, verification={...}}
\HEPartnerGroup{PILOTS}{PARTNER-8, PARTNER-9}
```

| Item | Keys |
| --- | --- |
| `HEWorkPackage` | `title`, `lead`, `objectives` |
| `HETask` | `title`, `lead`, `participants`, `months`, `after`; the body is the description |
| `HEDeliverable` | `title`, `description`, `lead`, `type`, `dissemination`, `month`, `updates`, `tasks` |
| `HEMilestone` | `title`, `wps`, `month`, `verification` |

- **Numbering.** Identifiers follow document order: `WP<n>`, `T<n>.<m>`,
  `D<n>.<k>` (within the work package) and `MS<j>`. The first argument is a
  LaTeX label: `\ref{task:dmp}` prints `T1.2` anywhere in Part B, and in the
  work-plan values themselves.
- **Months** are counted from month 1. `months` lists one or more periods
  (`{1-6, 18-24}`); an `M` prefix is accepted.
- **Partners** are Part A short names (`organisation.short_name`). A *group*
  leads or takes part as one entity: either declared with `\HEPartnerGroup`, or
  an affiliated entity (`participant.role` = `affiliated`) whose Part A
  `participant_link` points to another participant's number.
- **Codes.** `type`: R, DEM, DEC, DATA, DMP, ETHICS, SECURITY, OTHER.
  `dissemination`: PU, SEN, R-UE/EU-R, C-UE/EU-C, S-UE/EU-S.
- Unknown keys are reported, never ignored.

## Inferred values

| Value | Source |
| --- | --- |
| Work-package start/end (3.1a) | Earliest and latest month of its tasks |
| Work-package participants | Its leader and every task participant |
| Task participants | The task leader is always included |
| Lead participant number (3.1a) | Part A partner manifest |
| Work-package person-months (3.1a) | Sum of the Excel effort column (table 3.1f) |
| Deliverable order (3.1c) | Delivery month, then work package and position |

Blank values print as visible placeholders. TeX renders the tables itself, so a
direct LaTeX compilation (without Make or Python) still shows complete tables.

## Checks

`make check-work-plan` (included in `make check`, `make strict` and `make ci`)
writes `build/work-plan-checks.json` and `build/work-plan.yaml`.

**Errors** (fail `make check`):

- unknown short names or groups, duplicate labels, labels of the wrong kind
  (`after` and `tasks` take task labels, `wps` work-package labels);
- months outside 1..`\HEDuration`, periods that end before they start or
  overlap, updates not after the delivery month;
- unknown deliverable type or dissemination level;
- dependency cycles in `after`;
- with an Excel budget, per entity (a partner, or a group's members summed)
  and work package:
  - person-months above zero where the entity leads nothing and takes part in
    no task;
  - an explicit zero where it leads or takes part;
  - EFFORT work packages or leaders that differ from the work plan.

**Warnings**: a task starting before a task it depends on; a deliverable due
outside its producing tasks or led by a partner not in them; a deliverable
produced by another work package's tasks; a work-package leader in none of its
tasks; a milestone due before its work packages start; no DMP or
dissemination-and-exploitation plan by month 6 (the latter is recognised by
its title); a partner in no task.

**Incomplete** (reported in draft mode, errors with `make strict`): missing
titles, leaders, months, descriptions, objectives, deliverable fields,
milestone verification, and blank person-months where an entity takes part.

With `BUDGET_XLSX=` (TeX-only budgets) the effort cross-check is reported as
skipped.

## Budget workbook

`make budget-sync` copies the work-package identifiers into every partner
sheet's effort rows (by position) and writes each work package's leader into
the `EFFORT` sheet; for a group leader it takes the first member in participant
order. It refuses to drop an effort row that still holds person-months. Run it
after adding, removing or reordering work packages or changing a leader, with
the workbook saved and closed. `python3 scripts/budget_workbook.py --new` starts
a blank workbook from the same layout.

## YAML export

`build/work-plan.yaml` holds the project, participants (with links), groups,
work packages with tasks and deliverables (labels, resolved identifiers,
inferred spans and participants), milestones and, in Excel mode, each
partner's effort per work package. It is derived: edit the TeX sources.
It is written with the Python standard library.
