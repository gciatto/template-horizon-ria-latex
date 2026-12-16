# Without an explicit PYTHON, use .venv with requirements.txt installed,
# creating or updating it when needed. CI passes PYTHON to use system packages.
SYSTEM_PYTHON ?= python3
ifeq ($(origin PYTHON),undefined)
PYTHON := .venv/bin/python
VENV := .venv/.installed
endif
# Unspecified funding means standard RIA. An empty PAGE_LIMIT uses metadata.sty
# and the selected profile's default.
# FUNDING affects both parts. PAGE_LIMIT applies only to Part B.
FUNDING ?= standard
PAGE_LIMIT ?=
VERSION ?=
BUDGET_XLSX ?= $(wildcard budget.xlsx)
export FUNDING PAGE_LIMIT VERSION BUDGET_XLSX

.PHONY: all guidance submission guidance-a guidance-b submission-a submission-b \
        a part-a b part-b counts pages chars check check-admin check-budget \
        check-work-plan strict test ci dist clean distclean help budget-tables budget-sync \
        vscode-part-a vscode-part-b

all: guidance submission

ifdef VENV
$(VENV): requirements.txt
	$(SYSTEM_PYTHON) -m venv .venv
	.venv/bin/python -m pip install --quiet -r requirements.txt
	touch $@
endif

guidance: guidance-a guidance-b

submission: submission-a submission-b

guidance-a: $(VENV)
	$(PYTHON) scripts/build.py guidance --document part-a

guidance-b: $(VENV)
	$(PYTHON) scripts/build.py guidance --document part-b

submission-a: $(VENV)
	$(PYTHON) scripts/build.py submission --document part-a

submission-b: $(VENV)
	$(PYTHON) scripts/build.py submission --document part-b

a part-a: guidance-a submission-a

b part-b: guidance-b submission-b

# VS Code's LaTeX Workshop shows build/vscode/<root>.pdf (.vscode/settings.json).
vscode-part-a: guidance-a
vscode-part-b: guidance-b
vscode-part-a vscode-part-b:
	mkdir -p build/vscode
	cp build/guidance/$(@:vscode-%=%)-guidance.pdf build/vscode/$(@:vscode-%=%).pdf

counts: $(VENV) submission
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

check: $(VENV) check-admin check-budget check-work-plan submission
	$(PYTHON) scripts/count_pdf.py build/submission/part-a.pdf --check --json build/part-a-counts.json
	$(PYTHON) scripts/count_pdf.py build/submission/part-b.pdf --check --json build/counts.json

# Completeness is a separate author-requested check, never a blank-template CI gate.
strict: check
	$(PYTHON) scripts/check_admin.py --strict --json build/admin-strict-checks.json
	$(PYTHON) scripts/check_budget.py --strict --json build/budget-strict-checks.json
	$(PYTHON) scripts/check_work_plan.py --strict --json build/work-plan-strict-checks.json

test: $(VENV)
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
	@echo "make                 Build Part A and B, each with and without guidance"
	@echo "make a / b           Build both modes of the selected part"
	@echo "make guidance        Build both parts with coloured guidance"
	@echo "make submission      Build both parts without guidance"
	@echo "make pages / chars   Report PDF counts / source-field character checks"
	@echo "make check           Check fields, budgets, A4 pages and the Part B cap"
	@echo "make check-admin     Check Part A field types, lengths and partner records"
	@echo "make check-budget    Check partner budgets and consortium totals"
	@echo "make check-work-plan Check the work plan and its effort; write build/work-plan.yaml"
	@echo "make BUDGET_XLSX=budget.xlsx  Read Excel budgets and staff effort for both parts"
	@echo "make budget-tables BUDGET_XLSX=budget.xlsx  Export standalone LaTeX tables"
	@echo "make budget-sync     Copy work packages and leaders from the work plan into Excel"
	@echo "make strict          Also require completed administrative/budget fields"
	@echo "make test            Run layout, validation, build and packaging tests"
	@echo "make ci              Run every CI check, with logs and a Markdown summary"
	@echo "make dist            Validate, then package source, four PDFs and reports"
	@echo "make FUNDING=lump-sum  Select lump-sum rules and the 45-page Part B cap"
	@echo "make PAGE_LIMIT=30     Override a call-specific Part B page cap"
	@echo "make dist VERSION=2026.11.25-14-07  Set an explicit UTC release version"
	@echo "make PYTHON=python3  Use an existing Python instead of the automatic .venv"
