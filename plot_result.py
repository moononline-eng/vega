"""Draw the five groups from the saved figures of step C. Calculates nothing new.

    .\\.venv\\Scripts\\python plot_result.py
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

FIGURES = Path("docs/llm/result.json")
CHART = Path("docs/llm/result.png")
INK = "#1f2430"
MUTED = "#6b7280"
BLUE = "#2a78d6"


def draw(figures: dict, path: Path) -> None:
    figure, axes = plt.subplots(figsize=(8, 5), dpi=150)
    labels = []
    for index, group in enumerate(figures["groups"]):
        value = group["value"] * 100
        low = group["low"] * 100
        high = group["high"] * 100
        axes.bar(index, value, width=0.6, color=BLUE)
        axes.plot([index, index], [low, high], color=INK, linewidth=1.2)
        axes.annotate(f"{value:+.2f}%", (index, high), xytext=(0, 5), ha="center",
                      textcoords="offset points", color=INK, fontsize=10)
        labels.append(f"Group {index + 1}\nscores {group['lowest_score']:+d} to "
                      f"{group['highest_score']:+d}")
    axes.axhline(0, color=INK, linewidth=0.8)
    axes.set_xticks(range(len(labels)), labels, color=INK, fontsize=9)
    axes.set_ylabel("Average return minus SPY, percent", color=MUTED)
    axes.tick_params(axis="y", colors=MUTED)
    axes.set_title("Return over 5 trading days, by Claude's score", loc="left", color=INK,
                   fontsize=13, pad=26)
    axes.text(0, 1.03, "Five equally large groups, lowest scores to the left. Lines show the "
              "95% interval. Before costs.", transform=axes.transAxes, color=MUTED, fontsize=9)
    for side in ("top", "right", "bottom"):
        axes.spines[side].set_visible(False)
    axes.spines["left"].set_color("#d1d5db")
    axes.grid(axis="y", color="#e5e7eb", linewidth=0.7)
    axes.set_axisbelow(True)
    axes.margins(y=0.12)
    figure.tight_layout()
    figure.savefig(path)
    plt.close(figure)


if __name__ == "__main__":
    draw(json.loads(FIGURES.read_text(encoding="utf-8")), CHART)
