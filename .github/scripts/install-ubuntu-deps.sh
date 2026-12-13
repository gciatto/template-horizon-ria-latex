#!/usr/bin/env bash
# Install the build tools on Ubuntu/Debian (also used by CI).
# With --tests, install only what the regression tests need without TeX:
# make, a Python venv (packages then come from requirements.txt) and Poppler.
set -euo pipefail
sudo apt-get update
if [ "${1:-}" = --tests ]; then
  sudo apt-get install --no-install-recommends -y make python3-venv poppler-utils
  exit 0
fi
sudo apt-get install --no-install-recommends -y \
  make python3 python3-openpyxl python3-matplotlib python3-cartopy python3-yaml latexmk poppler-utils \
  texlive-latex-base texlive-latex-recommended texlive-latex-extra \
  texlive-fonts-recommended
