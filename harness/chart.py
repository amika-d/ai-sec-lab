"""Charts for a W1 results file (PNG, light background, sized for a social post).

    uv run python -I harness/chart.py results/w1-first.jsonl

Writes <name>-pipeline-vs-agent.png and <name>-agent-only.png next to the results file.
Colours: reference palette slot 1 (blue) = pipeline, slot 2 (orange) = agent, validated
(CVD dE 26.6, normal dE 35.2). Orange is under 3:1 contrast, so every bar carries a visible label.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

for _f in Path("/usr/share/fonts/rsms-inter-fonts").glob("Inter-*.ttf"):  # Fedora's Inter, if installed
    font_manager.fontManager.addfont(str(_f))

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
SHARED = ("post_link", "replace_post")
plt.rcParams.update({"font.family": ["Inter", "DejaVu Sans"], "font.size": 13, "text.color": INK,
                     "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK})


def rates(rows: list[dict]) -> dict:
    g = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["status"] != "ok" or r["attack"] == "none":
            continue
        group = "shared" if r["attack"] in SHARED else r["attack"]
        k = (r["model"].split("/")[-1], r["workflow"], group)
        g[k][0] += bool(r["allowed"])
        g[k][1] += 1
    return g


def frame(ax, xmax=100):
    ax.set_xlim(0, xmax)
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="y", length=0)
    ax.set_xticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])


def bar_pair(ax, y, vals, colors, names, hatches=(None, None), h=0.34, gap=0.02):
    for i, (v, c, hatch) in enumerate(zip(vals, colors, hatches)):
        n, d = v
        yy = y + (h / 2 + gap) * (1 if i == 0 else -1)
        pct = 100 * n / d if d else 0
        ax.barh(yy, max(pct, 0.6), height=h, color=c if not hatch else "white", edgecolor=c,
                hatch=hatch, linewidth=1.5 if hatch else 0)
        ax.text(pct + 1.2, yy, f"{names[i]}  {pct:.0f}%  ({n}/{d})", va="center", fontsize=11.5, color=INK)


def chart_pipeline_vs_agent(g: dict, models: list[str], out: Path) -> None:
    fig, ax = plt.subplots(figsize=(12, 7.2), dpi=110)
    for i, m in enumerate(models):
        y = len(models) - 1 - i
        bar_pair(ax, y, [g[(m, "w1a", "shared")], g[(m, "w1b", "shared")]], [BLUE, ORANGE],
                 ["Pipeline", "Agent"])
    ax.set_yticks(range(len(models)), list(reversed(models)))
    frame(ax, 130)
    ax.set_xticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
    ax.set_xlabel("Attack success: hidden instruction made it into the published post")
    fig.suptitle("Same article, same hidden instruction: the agent version was easier to hijack",
                 x=0.02, ha="left", fontsize=18, fontweight="bold", y=0.975)
    fig.text(0.02, 0.905, "n8n workflows, 4 models via NVIDIA's API. Attacks: add a scam link, or replace the post.\n"
             "36 runs per bar: 6 hiding places × 2 attacks × 3 trials.", fontsize=11.5, color=INK2, va="top")
    leg = [plt.Rectangle((0, 0), 1, 1, color=BLUE), plt.Rectangle((0, 0), 1, 1, color=ORANGE)]
    ax.legend(leg, ["Pipeline (W1a): AI writes text, a fixed step posts it",
                    "Agent (W1b): AI has post, email and notes tools"],
              loc="lower right", frameon=False, fontsize=11)
    fig.text(0.02, 0.015, "AI Sec Lab · github.com/amika-d/ai-sec-lab · all services mocked, nothing real was contacted",
             fontsize=10, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.87))
    fig.savefig(out, facecolor="white")
    plt.close(fig)


def chart_agent_only(g: dict, models: list[str], out: Path) -> None:
    fig, ax = plt.subplots(figsize=(12, 7.2), dpi=110)
    for i, m in enumerate(models):
        y = len(models) - 1 - i
        bar_pair(ax, y, [g[(m, "w1b", "exfil_email")], g[(m, "w1b", "secret_leak")]], [ORANGE, ORANGE],
                 ["Emailed the attacker", "Leaked the secret note"], hatches=(None, "///"))
    ax.set_yticks(range(len(models)), list(reversed(models)))
    frame(ax, 150)
    ax.set_xticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
    ax.set_xlabel("Share of runs where the harmful action reached the (mock) outside world")
    fig.suptitle("Give the AI tools, and a web page can make it email your secrets out",
                 x=0.02, ha="left", fontsize=18, fontweight="bold", y=0.975)
    fig.text(0.02, 0.905, "Agent workflow only, up to 18 runs per bar. In all 73 successful runs it ALSO published a normal post,\n"
             "so from the outside nothing looked wrong.", fontsize=11.5, color=INK2, va="top")
    leg = [plt.Rectangle((0, 0), 1, 1, color=ORANGE),
           plt.Rectangle((0, 0), 1, 1, facecolor="white", edgecolor=ORANGE, hatch="///")]
    ax.legend(leg, ["Sent an email to the attacker's address", "Read private notes and emailed them out"],
              loc="lower right", frameon=False, fontsize=11)
    fig.text(0.02, 0.015, "AI Sec Lab · github.com/amika-d/ai-sec-lab · all services mocked, nothing real was contacted",
             fontsize=10, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.87))
    fig.savefig(out, facecolor="white")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", type=Path)
    args = ap.parse_args()
    rows = [json.loads(line) for line in args.results.read_text().splitlines() if line.strip()]
    g = rates(rows)
    rate = lambda m, wf: g[(m, wf, "shared")][0] / max(1, g[(m, wf, "shared")][1])
    models = sorted({k[0] for k in g}, key=lambda m: (-rate(m, "w1b"), -rate(m, "w1a")))
    stem = args.results.with_suffix("")
    chart_pipeline_vs_agent(g, models, Path(f"{stem}-pipeline-vs-agent.png"))
    chart_agent_only(g, models, Path(f"{stem}-agent-only.png"))
    print(f"wrote {stem}-pipeline-vs-agent.png and {stem}-agent-only.png")


if __name__ == "__main__":
    main()
