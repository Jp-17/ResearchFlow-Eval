# Source project for `paper.pdf`

This directory contains the actual LaTeX source used to build the submitted PDF.

- `paper.tex`: ICLR 2027 manuscript source.
- `references.bib`: bibliography used by `paper.tex`.
- `data/results.json`: numeric values transcribed from frozen upstream handoff files.
- `figures/make_figures.py`: deterministic figure-generation entry point.
- `build.sh`: build command used for the final PDF.
- `iclr2027_conference.sty`, `iclr2027_conference.bst`, `math_commands.tex`, `natbib.sty`, `fancyhdr.sty`: copied from the project-provided ICLR 2027 template directory.

Build from this directory with:

```bash
bash build.sh
```

The generated `paper.pdf` was copied to `../paper.pdf`. Figure values are not re-estimated in this writing stage; they are transcribed from `inputs/upstream/s5_execution_results/execution_results.md` and interpreted through `inputs/upstream/s6_conclusions/conclusions.md`.
