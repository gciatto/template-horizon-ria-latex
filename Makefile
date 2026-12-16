# Recipes run only Make and Python, so they work in cmd.exe, PowerShell or sh.
ifeq ($(OS),Windows_NT)
DEFAULT_PYTHON := python
VENV_PYTHON := ".venv/Scripts/python.exe"
else
DEFAULT_PYTHON := python3
VENV_PYTHON := .venv/bin/python
endif
# Without an explicit PYTHON, use .venv with requirements.txt installed,
# creating or updating it when needed. CI passes PYTHON to use system packages.
ifeq ($(origin PYTHON),undefined)
PYTHON := $(VENV_PYTHON)
VENV := .venv/.installed
endif
ifeq ($(origin SYSTEM_PYTHON),undefined)
SYSTEM_PYTHON := $(if $(VENV),$(DEFAULT_PYTHON),$(PYTHON))
endif
ifneq ($(shell $(SYSTEM_PYTHON) -c "import sys; print(int(sys.version_info >= (3, 9)))"),1)
$(error Python 3.9 or newer is not available as $(SYSTEM_PYTHON). Install it (Windows: winget install -e --id Python.Python.3.13; macOS: brew install python; Debian/Ubuntu: sudo apt-get install python3 python3-venv), open a new terminal and rerun make, or select one with make SYSTEM_PYTHON=...)
endif
# Unspecified funding means standard RIA. An empty PAGE_LIMIT uses metadata.sty
# and the selected profile's default.
# FUNDING affects both parts. PAGE_LIMIT applies only to Part B.
FUNDING ?= standard
PAGE_LIMIT ?=
VERSION ?=
BUDGET_XLSX ?= $(wildcard budget.xlsx)
# VIEW_DIR=build/vscode writes every mode to build/vscode/part-?.pdf (editors).
VIEW_DIR ?=
export FUNDING PAGE_LIMIT VERSION BUDGET_XLSX VIEW_DIR

.PHONY: all guidance submission guidance-a guidance-b submission-a submission-b \
        a part-a b part-b counts pages chars check check-admin check-budget \
        check-work-plan strict test ci dist clean distclean help budget-tables budget-sync \
        tools install-tools latex-tools poppler-tools \
        guidance-part-a guidance-part-b submission-part-a submission-part-b

all: guidance submission

ifdef VENV
$(VENV): requirements.txt
	@$(SYSTEM_PYTHON) scripts/check_tools.py venv
	$(SYSTEM_PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --quiet -r requirements.txt
	$(VENV_PYTHON) -c "open('$@', 'w').close()"
endif

# Checked before each build: missing tools stop it with install commands.
tools:
	@$(SYSTEM_PYTHON) scripts/check_tools.py

install-tools:
	@$(SYSTEM_PYTHON) scripts/check_tools.py --install

latex-tools:
	@$(SYSTEM_PYTHON) scripts/check_tools.py latex

poppler-tools:
	@$(SYSTEM_PYTHON) scripts/check_tools.py poppler

guidance: guidance-a guidance-b

submission: submission-a submission-b

guidance-a: latex-tools $(VENV)
	$(PYTHON) scripts/build.py guidance --document part-a

guidance-b: latex-tools $(VENV)
	$(PYTHON) scripts/build.py guidance --document part-b

submission-a: latex-tools $(VENV)
	$(PYTHON) scripts/build.py submission --document part-a

submission-b: latex-tools $(VENV)
	$(PYTHON) scripts/build.py submission --document part-b

a part-a: guidance-a submission-a

b part-b: guidance-b submission-b

# Named after the root file, for editors (LaTeX Workshop's %DOCFILE%).
guidance-part-a: guidance-a
guidance-part-b: guidance-b
submission-part-a: submission-a
submission-part-b: submission-b

counts: poppler-tools $(VENV) submission
	$(PYTHON) scripts/count_pdf.py build/submission/part-a.pdf --json build/part-a-counts.json
	$(PYTHON) scripts/count_pdf.py build/submission/part-b.pdf --json build/counts.json

pages: counts

chars: counts check-admin

check-admin: $(VENV)
	$(PYTHON) scripts/check_admin.py --json build/admin-checks.json

check-budget: $(VENV)
	$(PYTHON) scripts/check_budget.py --json build/budget-checks.json

check-work-plan: $(VENV)
	$(PYTHON) scripts/check_work_plan.py --json build/work-plan-checks.json --output-dir build

budget-tables: $(VENV)
	$(PYTHON) scripts/budget_excel.py "$(BUDGET_XLSX)" --output build/excel-budget

budget-sync: $(VENV)
	$(PYTHON) scripts/budget_workbook.py "$(BUDGET_XLSX)"

check: poppler-tools $(VENV) check-admin check-budget check-work-plan submission
	$(PYTHON) scripts/count_pdf.py build/submission/part-a.pdf --check --json build/part-a-counts.json
	$(PYTHON) scripts/count_pdf.py build/submission/part-b.pdf --check --json build/counts.json

# Completeness is a separate author-requested check, never a blank-template CI gate.
strict: check
	$(PYTHON) scripts/check_admin.py --strict --json build/admin-strict-checks.json
	$(PYTHON) scripts/check_budget.py --strict --json build/budget-strict-checks.json
	$(PYTHON) scripts/check_work_plan.py --strict --json build/work-plan-strict-checks.json

test: poppler-tools $(VENV)
	$(PYTHON) -m unittest discover -s tests -v

ci: $(VENV)
	$(PYTHON) scripts/ci.py run

# make ci builds all four PDFs and runs every check; its summary becomes the release notes.
dist: $(VENV) ci
	$(PYTHON) scripts/package.py --require-pdfs

clean:
	$(SYSTEM_PYTHON) -c "import shutil; shutil.rmtree('build', ignore_errors=True)"

distclean: clean
	$(SYSTEM_PYTHON) -c "import shutil; shutil.rmtree('dist', ignore_errors=True)"

help:
	$(info make tools           Check the build tools and print install commands)
	$(info make install-tools   Install missing build tools with the system package manager)
	$(info make                 Build Part A and B, each with and without guidance)
	$(info make a / b           Build both modes of the selected part)
	$(info make guidance        Build both parts with coloured guidance)
	$(info make submission      Build both parts without guidance)
	$(info make pages / chars   Report PDF counts / source-field character checks)
	$(info make check           Check fields, budgets, A4 pages and the Part B cap)
	$(info make check-admin     Check Part A field types, lengths and partner records)
	$(info make check-budget    Check partner budgets and consortium totals)
	$(info make check-work-plan Check the work plan and its effort; write build/work-plan.yaml)
	$(info make BUDGET_XLSX=budget.xlsx  Read Excel budgets and staff effort for both parts)
	$(info make budget-tables BUDGET_XLSX=budget.xlsx  Export standalone LaTeX tables)
	$(info make budget-sync     Copy work packages and leaders from the work plan into Excel)
	$(info make strict          Also require completed administrative/budget fields)
	$(info make test            Run layout, validation, build and packaging tests)
	$(info make ci              Run every CI check, with logs and a Markdown summary)
	$(info make dist            Validate, then package source, four PDFs and reports)
	$(info make FUNDING=lump-sum  Select lump-sum rules and the 45-page Part B cap)
	$(info make PAGE_LIMIT=30     Override a call-specific Part B page cap)
	$(info make dist VERSION=2026.11.25-14-07  Set an explicit UTC release version)
	$(info make PYTHON=python3  Use an existing Python instead of the automatic .venv)
