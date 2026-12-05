"""Rebuild the paper figures from the indexed observations in docs/data."""
import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "data"
TEAL = "#17665E"
BLUE = "#476A8C"
ORANGE = "#AB4C2A"
INK = "#1C302F"
GRID = "#DCE4E3"
mpl.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "text.color": INK,
    "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.spines.right": False, "axes.spines.top": False, "axes.spines.left": False,
    "axes.axisbelow": True, "pdf.fonttype": 42, "pdf.compression": 9,
})


def load(path):
    return json.loads(path.read_text())


def boundary():
    case = DATA / "multi-game/04979c7/game-aware/three-games"
    result = load(case / "postprocessed.json")
    tad = load(case / "tad/predictions.json")["rallies"]
    cut = result["games"][0]["end_s"]
    fig, ax = plt.subplots(figsize=(3.53, 1.38))
    fig.subplots_adjust(left=.19, right=.98, bottom=.29, top=.82)
    ax.set_xlim(210, 232)
    ax.set_ylim(-.5, 1.6)
    ax.axvspan(219.5, 222.5, color="#E2EBE7")
    ax.axvline(cut, color=TEAL, linewidth=1.0, linestyle="--")
    visible = [r for r in tad if r["start_s"] < 232 and r["end_s"] > 210]
    for i, row in enumerate(visible):
        level = .62 + i / max(1, len(visible) - 1) * .84
        ax.plot([row["start_s"], row["end_s"]], [level, level],
                color=BLUE, lw=1.8, solid_capstyle="butt", clip_on=True)
    for row in result["rallies"]:
        if row["end_s"] > 210 and row["start_s"] < 232:
            ax.plot([row["start_s"], row["end_s"]], [0, 0], lw=5,
                    solid_capstyle="butt", color=TEAL)
    ax.text(cut, 1.75, f"cut {cut:.1f} s", ha="center", color=TEAL, weight="bold")
    ax.set_yticks([1, 0], ["TAD", "Output"])
    ax.set_xticks([210, 215, 220, 225, 230])
    ax.set_xlabel("Original video time (s)", labelpad=2)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", length=2, width=.6)
    ax.spines["bottom"].set_color("#7D9390")
    fig.savefig(HERE / "boundary.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def errors():
    rows = load(DATA / "rally-detection/c836c83/score-constraints/summary.json")["per_video"]
    fig, ax = plt.subplots(figsize=(3.53, 1.65))
    fig.subplots_adjust(left=.19, right=.96, bottom=.29, top=.8)
    rows = sorted(rows, key=lambda r: r["event_05_f1"])
    names = {"chen":"Chen", "hayata":"Hayata", "sun":"Sun", "nina":"Mittelham",
             "wang":"Wang", "harimoto":"Harimoto"}
    for i, row in enumerate(rows):
        f1, coverage = row["event_05_f1"], row["duration_recall"]
        ax.plot([f1, coverage], [i, i], lw=1.1, color="#A2AEAB")
        ax.scatter([f1], [i], s=25, c=BLUE, marker="s", zorder=3)
        ax.scatter([coverage], [i], s=26, c=ORANGE, marker="o", zorder=4)
    ax.set_yticks(range(len(rows)), [names[r["video_id"]] for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(.74, 1.015)
    ax.set_xticks([.75,.8,.85,.9,.95,1], ["75","80","85","90","95","100"])
    ax.set_xlabel("Score (%)", labelpad=1)
    ax.grid(axis="x", color=GRID, lw=.6)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", length=2, width=.6)
    ax.spines["bottom"].set_color("#7D9390")
    markers = [Line2D([], [], color=c, marker=m, markersize=4, linestyle="none", label=l)
               for c,m,l in [(BLUE,"s","Event F1"),(ORANGE,"o","Time recall")]]
    ax.legend(handles=markers, loc="lower center", bbox_to_anchor=(.5,1.005),
              frameon=False, ncol=2, columnspacing=1.4, handlelength=.8)
    fig.savefig(HERE / "interval-scores.pdf", metadata={"CreationDate": None})
    plt.close(fig)


if __name__ == "__main__":
    boundary()
    errors()
