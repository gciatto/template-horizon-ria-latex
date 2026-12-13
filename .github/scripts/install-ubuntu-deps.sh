#!/usr/bin/env bash
# Install the build tools on Ubuntu/Debian (also used by CI).
set -euo pipefail
sudo apt-get update
sudo apt-get install --no-install-recommends -y \
  make python3 python3-openpyxl python3-matplotlib python3-cartopy python3-yaml latexmk poppler-utils \
  texlive-latex-base texlive-latex-recommended texlive-latex-extra \
  texlive-fonts-recommended
