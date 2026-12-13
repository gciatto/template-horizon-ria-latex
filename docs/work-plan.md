# Work plan

The work plan is written once, in `part-b/work-plan/`, and everything else
derives from it: Part B tables 3.1a–3.1e, the Gantt and PERT charts, the work
packages and leaders of `budget.xlsx`, the effort cross-check and the reports
under `build/`.

## Files

| File | Content |
| --- | --- |
| `part-b/work-plan/work-plan.tex` | Ordered manifest: partner groups and one `\input` per file below |
| `part-b/work-plan/wp-*.tex` | One work package each, with its tasks and deliverables |
| `part-b/work-plan/milestones.tex` | Milestones |
| `part-b/work-plan/risks.tex` | Critical risks (table 3.1e) |
| `part-b/work-plan/locations.tex` | Partner coordinates for the map |
| `he-workplan26.sty` | Presentation: collection pass, numbering, tables |
| `scripts/work_plan.py` | Reader shared by the checks, the budget sync, the figures and the reports |
| `scripts/work_plan_figures.py` | Gantt, PERT and partner-map figures |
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
\HERisk{risk:data}{title={...}, wps={wp:mgmt}, likelihood=Medium, severity=High,
    description={...}, mitigation={...}}
\HEPartnerGroup{PILOTS}{PARTNER-8, PARTNER-9}
\HEPartnerLocation{COORDINATOR}{44.4949, 11.3426}
```

| Item | Keys |
| --- | --- |
| `HEWorkPackage` | `title`, `lead`, `objectives`, `description` (optional run-in introduction in the compact table 3.1b) |
| `HETask` | `title`, `lead`, `participants`, `months`, `after`; the body is the description |
| `HEDeliverable` | `title`, `description`, `lead`, `type`, `dissemination`, `month`, `updates`, `tasks` |
| `HEMilestone` | `title`, `wps`, `month`, `verification` |
| `HERisk` | `title`, `wps`, `likelihood`, `severity` (Low, Medium or High), `description`, `mitigation` |

- **Numbering.** Identifiers follow document order: `WP<n>`, `T<n>.<m>`,
  `D<n>.<k>` (within the work package), `MS<j>` and `R<i>`. The first argument is a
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
| Duration (compact 3.1a) | End month − start month + 1 |
| "Participants: ALL" (compact 3.1b) | The task's leader and participants cover every Part A participant |
| Delivered/updated (compact 3.1d) | Deliverables of the milestone's WPs first delivered, or revised, after the previous milestone and no later than this one; runs compressed (D1.1–3) |

## Table layouts

Tables 3.1a–3.1e use a compact layout by default, adapted from submitted
proposals: the leader as `number/short name`, a duration column, one boxed
block per work package with run-in objectives and task paragraphs, and
two-row deliverable, milestone and risk entries with the description, means
of verification or mitigation on the second row. `\HEWorkPlanLayout{official}` in `part-b.tex`
restores the V5.1 columns. The data and the checks are the same in both.
`\HETableTitle[note]{3.1x}{Title}` adds a note after a table title and
`\HETableRemark{...}` a remark line; 3.1c prints one automatically when a
deliverable has updates.

Blank values print as visible placeholders. TeX renders the tables itself, so a
direct LaTeX compilation (without Make or Python) still shows complete tables.

## Checks

`make check-work-plan` (included in `make check`, `make strict` and `make ci`)
writes `build/work-plan-checks.json` and the reports below.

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
its title); a partner in no task; once any location is declared, a partner
without one (the map would omit it). An unparsable or out-of-range location,
or one for an unknown short name, is reported as a problem in the files.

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

## Figures

The Part B build (`make`, through `scripts/build.py`) draws into
`build/work-plan-figures/`, and `\HEWorkPlanFigure{name}{caption}{label}`
includes each figure with a numbered caption:

| Figure | Place | Content |
| --- | --- | --- |
| `gantt-wps` | 3.1, Timing and interrelationships | Work-package bars with deliverables (● first version, ○ primed revisions) and milestones (dashed) |
| `gantt-tasks` | 3.1 | Task bars under their work-package bars, with each deliverable on its producing task active in that month |
| `pert-wps` | 3.1 | Work packages linked when a task depends (`after`) on another work package's task; work packages without such links are drawn as bands |
| `partner-map` | 3.2, Complementarity and contributions | Participants placed by `\HEPartnerLocation`, labelled with number, short name and Part A town; the marker shape is the Part A organisation type |

Every figure colours participants the same way: one colour per participant in
Part A order, then one per declared group, with a legend by short name (a group
lists its members). Gantt bars and PERT nodes take their leader's colour; map
markers their participant's. Each bar carries its work-package or task name,
inside the bar when it fits and beside it otherwise; shorten a title that fits
neither. Gantt and PERT charts are TikZ in the document fonts; a long task chart
is split into several pictures that may break across pages. The map needs
matplotlib and cartopy (`requirements.txt`, installed into `.venv` by
default) and downloads Natural Earth coastlines on first use; it is redrawn
only when the located participants change. Coordinates are typed in
(latitude, longitude, decimal degrees), so no partner address is sent to an
online geocoding service.

A figure that is missing, because Part B was compiled directly or the map could
not be drawn, prints as a visible placeholder box; the build reports why the map
was skipped. Remove a `\HEWorkPlanFigure` line to drop a figure. Figures count
toward the Part B page limit.

## Reports

| File | Content |
| --- | --- |
| `build/work-plan.csv` | One row per work package, task, deliverable and milestone |
| `build/work-plan-timeline.txt` | Month by month: starts, pauses, resumptions and ends of tasks and work packages; deliverables and revisions; milestones |
| `build/work-plan-load.md` | Per participant: work-package, task and deliverable leads, work packages and tasks joined, task-months |
| `build/work-plan.yaml` | The work plan as data (below) |

## YAML export

`build/work-plan.yaml` holds the project, participants (with links, town, organisation type and location), groups,
work packages with tasks and deliverables (labels, resolved identifiers,
inferred spans and participants), milestones and, in Excel mode, each
partner's effort per work package. It is derived: edit the TeX sources.
It is written with the Python standard library.
