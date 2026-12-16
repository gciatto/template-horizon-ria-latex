#!/usr/bin/env python3
"""Check the build tools; print, or with --install run, commands for missing ones.

Make runs this before building. It uses only the standard library because it
runs before .venv exists: Python packages come from requirements.txt instead.
"""
import argparse
import importlib.util
import platform
import shutil
import subprocess
import sys

SYSTEM = platform.system()  # Darwin, Linux or Windows
APT = shutil.which("apt-get") is not None
TEXLIVE_APT = ("latexmk texlive-latex-base texlive-latex-recommended "
               "texlive-latex-extra texlive-fonts-recommended")
# Install commands per group, for this system. None: no known command.
INSTALL = {
    "Darwin": {
        "venv": None,
        "latex": "brew install --cask mactex-no-gui",
        "perl": None,
        "poppler": "brew install poppler",
    },
    "Linux": {
        "venv": "sudo apt-get install -y python3-venv" if APT else None,
        "latex": "sudo apt-get install -y " + TEXLIVE_APT if APT else None,
        "perl": "sudo apt-get install -y perl" if APT else None,
        "poppler": "sudo apt-get install -y poppler-utils" if APT else None,
    },
    "Windows": {
        "venv": None,
        "latex": "winget install -e --id MiKTeX.MiKTeX",
        "perl": "winget install -e --id StrawberryPerl.StrawberryPerl",
        "poppler": "winget install -e --id oschwartz10612.Poppler",
    },
}.get(SYSTEM, {})
HINTS = {
    "venv": "Python's venv and ensurepip modules (python3-venv)",
    "latex": "a TeX distribution with pdfLaTeX, BibTeX and latexmk (TeX Live, MacTeX or MiKTeX)",
    "perl": "Perl, which latexmk runs on",
    "poppler": "Poppler's pdfinfo and pdftotext",
}


def runs(*command):
    try:
        return subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def missing(group):
    """Return what is missing from a group, or an empty list."""
    if group == "venv":
        return [m for m in ("venv", "ensurepip") if importlib.util.find_spec(m) is None]
    if group == "latex":
        return [t for t in ("pdflatex", "bibtex", "latexmk") if shutil.which(t) is None]
    if group == "perl":  # MiKTeX's latexmk needs a separate Perl; TeX Live bundles one.
        return [] if shutil.which("latexmk") is None or runs("latexmk", "-v") else ["perl"]
    return [t for t in ("pdfinfo", "pdftotext") if shutil.which(t) is None]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups", nargs="*", metavar="{venv,latex,poppler}",
                        help="what to check (default: everything)")
    parser.add_argument("--install", action="store_true",
                        help="run the install commands for missing tools")
    args = parser.parse_args()
    groups = list(args.groups or ("venv", "latex", "poppler"))
    if not set(groups) <= {"venv", "latex", "poppler"}:
        parser.error("groups must be venv, latex or poppler")
    if "latex" in groups:
        groups.append("perl")
    absent = {group: missing(group) for group in groups}
    absent = {group: names for group, names in absent.items() if names}
    if not absent:
        if not args.groups:
            print("All build tools are installed.")
        return 0
    commands = []
    for group, names in absent.items():
        command = INSTALL.get(group)
        print(f"Missing {', '.join(names)}: install {HINTS[group]}.", file=sys.stderr)
        print(f"  {command}" if command else "  See README.md, Build and check.", file=sys.stderr)
        if command:
            commands.append(command)
    if SYSTEM == "Darwin" and commands and shutil.which("brew") is None:
        print("Homebrew runs these commands: see https://brew.sh", file=sys.stderr)
    if args.install and commands:
        for command in commands:
            print("$ " + command, file=sys.stderr)
            if subprocess.run(command.split()).returncode:
                return 1
        print("Installed. Open a new terminal so the new tools are on PATH, then rerun make.",
              file=sys.stderr)
        return 0
    if commands:
        print("Run these commands, or `make install-tools` to run them for you.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
