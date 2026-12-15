# Localizing Rallies in Table Tennis Broadcasts with Score-Transition Constraints

RallyMark is the application used to demonstrate the method. The paper studies rally localization under delayed and incomplete scoreboard updates. Athlete review time is a separate outcome with a [proposed evaluation](../005-playback-and-system-validation.md#运动员复盘时间). The existing PDF and source filenames are retained for stable links.

[Method contributions (中文)](submission/contributions.md) · [Paper narrative (中文)](submission/story.md) · [Conference outline (中文)](submission/README.md) · [Evaluation criteria (中文)](submission/learning.md)

[Read the paper](RallyMark.pdf) · [LaTeX source](RallyMark.tex) · [References](references.bib) · [Experimental evidence](../data/README.md)

The manuscript uses Elsevier’s `elsarticle` class with the `final,5p,twocolumn` options and numerical references. The project byline identifies this repository edition. A submission will need the named authors, affiliations and declarations required by the selected venue. [Elsevier class distribution](https://ctan.org/pkg/elsarticle)

From this directory, compile with Tectonic, or with a TeX Live installation containing `elsarticle` and `latexmk`.

```sh
tectonic RallyMark.tex
# Alternatively:
latexmk -xelatex RallyMark.tex
```

The two figures are included as vector PDFs. To regenerate them from the archived predictions and metrics, run `python figures/draw.py` in a Python environment with Matplotlib. Each figure resolves data paths relative to the repository.
