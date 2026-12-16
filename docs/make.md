# Make targets

Run Make from the repository root. Each target first runs the targets it
depends on, so `make check` also builds the clean PDFs it checks. `make help`
prints a compact list. Recipes call only Make and Python, so every target works
from a POSIX shell, Command Prompt or PowerShell.

## Dependencies

Solid arrows point from a target to the targets it runs first. Dashed arrows
show the targets that `make ci` runs as separate checks.

```mermaid
flowchart LR
  all --> guidance & submission
  guidance --> guidance-a & guidance-b
  submission --> submission-a & submission-b
  a["a / part-a"] --> guidance-a & submission-a
  b["b / part-b"] --> guidance-b & submission-b
  guidance-part-a --> guidance-a
  guidance-part-b --> guidance-b
  submission-part-a --> submission-a
  submission-part-b --> submission-b
  guidance-a & guidance-b & submission-a & submission-b --> latex-tools & venv
  pages --> counts
  chars --> counts & check-admin
  counts --> poppler-tools & venv & submission
  check --> poppler-tools & check-admin & check-budget & check-work-plan & submission
  strict --> check
  test --> poppler-tools & venv
  check-admin & check-budget & check-work-plan & budget-tables & budget-sync --> venv
  dist --> ci
  ci --> venv
  ci -.-> test & guidance-a & guidance-b & submission-a & submission-b
  ci -.-> check-admin & check-budget & check-work-plan
  distclean --> clean
  venv[".venv (when PYTHON is not set)"]
```

`tools`, `install-tools` and `help` stand alone. `venv` is the
`.venv/.installed` marker: Make creates `.venv` and installs
[requirements.txt](../requirements.txt) on first use, and again whenever that
file changes. Passing `PYTHON=...` skips it and uses that interpreter's
packages instead.

## Tools

| Target | Purpose and effect |
| --- | --- |
| `tools` | Checks Python's venv support, the LaTeX tools (pdfLaTeX, BibTeX, latexmk and the Perl it runs on) and Poppler. Prints an install command for each missing tool; fails if any is missing. |
| `install-tools` | Runs those install commands (Homebrew, apt or winget) for the missing tools. Open a new terminal afterwards so they are on `PATH`. |
| `latex-tools`, `poppler-tools` | The same check for one group. Builds and PDF checks run these first. |

Before any target, Make checks for Python 3.9 or newer and stops with install
instructions if it is missing.

## Building PDFs

| Target | Purpose and effect |
| --- | --- |
| `all` (plain `make`) | Builds both parts with and without guidance. |
| `guidance` | Builds `build/guidance/part-a-guidance.pdf` and `part-b-guidance.pdf`, with blue author guidance, for drafting. |
| `submission` | Builds the clean `build/submission/part-a.pdf` and `part-b.pdf`. |
| `guidance-a`, `guidance-b`, `submission-a`, `submission-b` | Build one part in one mode. |
| `a` / `part-a`, `b` / `part-b` | Build one part in both modes. |
| `guidance-part-a`, `submission-part-b` and similar | Aliases named after the root file, used by the VS Code recipes. |

Every build regenerates the Excel budget tables (from `budget.xlsx`) and, for
Part B, the work-plan figures, rewriting files only when their content changes.
latexmk then runs pdfLaTeX and BibTeX as often as needed and writes SyncTeX
data next to each PDF.

## Checks and reports

| Target | Purpose and effect |
| --- | --- |
| `check` | Builds the clean PDFs, then checks administrative fields, budgets, the work plan, A4 page size, guidance removal and the Part B page cap. Unfinished fields are reported but allowed. |
| `strict` | Runs `check`, then also fails on missing administrative, budget or work-plan information. |
| `check-admin` | Checks Part A field types, lengths and partner records; writes `build/admin-checks.json`. |
| `check-budget` | Checks each partner budget and the consortium totals; writes `build/budget-checks.json`. |
| `check-work-plan` | Checks the work plan and its effort; writes `build/work-plan-checks.json` and the `build/work-plan.yaml`, `.csv`, `-timeline.txt` and `-load.md` reports. |
| `counts` / `pages` | Reports pages and extracted characters of both clean PDFs; writes `build/part-a-counts.json` and `build/counts.json`. |
| `chars` | `counts` plus the administrative field-length checks. |

## Budget workbook

| Target | Purpose and effect |
| --- | --- |
| `budget-sync` | Copies the work packages and their leaders from the work plan into `budget.xlsx`. This changes the workbook itself. |
| `budget-tables` | Exports the Excel budget as standalone LaTeX tables under `build/excel-budget/`. |

## Tests, CI and releases

| Target | Purpose and effect |
| --- | --- |
| `test` | Runs the regression tests. Tests that need LaTeX are skipped when it is missing. |
| `ci` | Runs the tests, then builds all four PDFs and runs every check, each independently with its own log. Writes `build/ci/` with logs, JSON results and a Markdown summary. GitHub Actions runs this. |
| `dist` | Runs `ci`, then packages the sources, four PDFs, budget workbook, reports and checksums as `dist/he-ria26-<version>-*`. |
| `clean` | Deletes `build/`. |
| `distclean` | Deletes `build/` and `dist/`. |
| `help` | Prints a compact list of targets and options. |

## Options

Pass options on the command line, for example `make check FUNDING=lump-sum`.

| Option | Effect |
| --- | --- |
| `FUNDING=lump-sum` | Selects lump-sum rules and their Part B page cap. Unset or empty means standard RIA. |
| `PAGE_LIMIT=30` | Overrides the Part B page cap with a call-specific limit. |
| `BUDGET_XLSX=` | Empty: ignore `budget.xlsx` and use the TeX-only budgets. Another path selects another workbook. |
| `VERSION=2026.11.25-14-07` | Sets the UTC release version for `dist`. |
| `VIEW_DIR=build/vscode` | Writes every mode of a part to the same `build/vscode/part-a.pdf` or `part-b.pdf`, for editors. |
| `PYTHON=python3` | Uses an existing interpreter, and its packages, instead of `.venv`. |
| `SYSTEM_PYTHON=py` | Selects the Python that creates `.venv` and runs the tool checks. |
