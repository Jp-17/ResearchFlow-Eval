#!/usr/bin/env bash
set -euo pipefail

python3 figures/make_figures.py
pdflatex -interaction=nonstopmode paper.tex
bibtex paper
pdflatex -interaction=nonstopmode paper.tex
pdflatex -interaction=nonstopmode paper.tex
