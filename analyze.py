"""Turn promptfoo output into the README table + chart.

    uv run analyze.py results/full-run.json

Accuracy = share of (test x repeat) runs that passed every assertion.
Cost per 1,000 leads = mean tokens per call x list price (prices below, USD per 1M tokens).
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

# USD per 1M tokens (input, output). None = no published price.
# Claude: Anthropic list prices (Haiku 5.5 rate applies to prompts <=100K tokens).
# Groq: console.groq.com/docs/model/openai/gpt-oss-120b. Ergo: not on the Bedrock pricing page yet.
PRICES: dict[str, tuple[float, float] | None] = {
    "claude haiku 5.5": (0.10, 0.50),
    "claude sonnet 5.5": (2.00, 10.00),
    "groq gpt-oss-120b": (0.33, 0.71),
    "amazon ergo": None,
    "local qwen3.5-4b": (0.0, 0.0),
    "local qwen3.5-9b": (0.0, 0.0),
}
TIERS = {"b": "basic", "h": "hard", "x": "expert"}

# Reference palette (dataviz skill, light mode)
SURFACE, INK, INK_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
TIER_COLORS = {"basic": "#2a78d6", "hard": "#eb6834", "expert": "#1baf7a"}
KIND_COLORS = {"cloud": "#2a78d6", "local": "#eb6834"}


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text())["results"]["results"]


def summarize(rows: list[dict]) -> dict[str, dict]:
    by_model: dict[str, dict] = defaultdict(lambda: {
        "tiers": defaultdict(lambda: [0, 0]), "lat": [], "tin": [], "tout": [], "fails": defaultdict(int)})
    for r in rows:
        m = by_model[r["provider"]["label"]]
        desc = r["testCase"]["description"]
        tier = TIERS[desc.split("-", 1)[0]]
        m["tiers"][tier][1] += 1
        if r.get("success"):
            m["tiers"][tier][0] += 1
        else:
            m["fails"][desc] += 1
        m["lat"].append(r.get("latencyMs", 0) / 1000)
        usage = (r.get("response") or {}).get("tokenUsage") or {}
        m["tin"].append(usage.get("prompt", 0))
        m["tout"].append(usage.get("completion", 0))

    out = {}
    for name, m in by_model.items():
        passed = sum(p for p, _ in m["tiers"].values())
        total = sum(n for _, n in m["tiers"].values())
        price = PRICES.get(name)
        cost = None
        if price is not None:
            cost = (statistics.mean(m["tin"]) * price[0] + statistics.mean(m["tout"]) * price[1]) / 1e6 * 1000
        out[name] = {
            "acc": passed / total,
            "tiers": {t: p / n for t, (p, n) in m["tiers"].items()},
            "p50": statistics.median(m["lat"]),
            "cost_1k": cost,
            "fails": dict(m["fails"]),
            "runs": total,
        }
    return dict(sorted(out.items(), key=lambda kv: (-kv[1]["acc"], kv[1]["p50"])))


def table(s: dict[str, dict]) -> str:
    lines = ["| Model | Overall | Basic | Hard | Expert | Median latency | Cost / 1,000 leads |",
             "|---|---|---|---|---|---|---|"]
    for name, v in s.items():
        t = v["tiers"]
        cost = "unpublished" if v["cost_1k"] is None else ("free (local)" if v["cost_1k"] == 0 else f"${v['cost_1k']:.3f}")
        pct = lambda k: f"{t[k]:.0%}" if k in t else "-"
        lines.append(f"| {name} | **{v['acc']:.0%}** | {pct('basic')} | {pct('hard')} | {pct('expert')} "
                     f"| {v['p50']:.1f}s | {cost} |")
    return "\n".join(lines)


def style(ax) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=9)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def chart(s: dict[str, dict], path: Path) -> None:
    names = list(s)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5.2), facecolor=SURFACE,
                                 gridspec_kw={"width_ratios": [1.15, 1]})

    # Panel 1: accuracy by tier (horizontal grouped bars, best model on top)
    h = 0.24
    for i, tier in enumerate(TIER_COLORS):
        ys = [len(names) - 1 - k + (1 - i) * (h + 0.02) for k in range(len(names))]
        a1.barh(ys, [s[n]["tiers"].get(tier, 0) * 100 for n in names], height=h,
                color=TIER_COLORS[tier], label=tier, edgecolor=SURFACE, linewidth=1)
    a1.set_yticks(range(len(names)), list(reversed(names)), color=INK, fontsize=10)
    a1.set_xlim(0, 105)
    a1.set_xlabel("Tests passed (%)", color=INK_2, fontsize=9)
    a1.set_title("Accuracy by test difficulty", loc="left", color=INK, fontsize=12, fontweight="bold", pad=26)
    style(a1)
    a1.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, fontsize=9, labelcolor=INK_2,
              handlelength=1, borderaxespad=0.3)

    # Panel 2: overall accuracy vs cost (only models with a known price)
    priced = {n: v for n, v in s.items() if v["cost_1k"] is not None}
    floor = 0.001  # local models are free; plot them at the left edge, labelled "free"
    top_cost = max(v["cost_1k"] for v in priced.values())
    seen_acc: dict[int, int] = {}
    for n, v in sorted(priced.items(), key=lambda kv: kv[1]["cost_1k"]):
        kind = "local" if n.startswith("local") else "cloud"
        x = max(v["cost_1k"], floor)
        a2.scatter(x, v["acc"] * 100, s=90, color=KIND_COLORS[kind], edgecolor=SURFACE, linewidth=2, zorder=3)
        label = f"{n}\n{'free' if v['cost_1k'] == 0 else f'${v['cost_1k']:.3f}'}"
        if kind == "cloud":  # cloud points cluster near the top: label above; a tie at the same accuracy goes below
            key = round(v["acc"] * 100)
            below = seen_acc.get(key, 0) % 2 == 1  # alternate above/below among ties
            seen_acc[key] = seen_acc.get(key, 0) + 1
            a2.annotate(label, (x, v["acc"] * 100), textcoords="offset points", xytext=(0, -10 if below else 9),
                        ha="center", va="top" if below else "bottom", fontsize=8.5, color=INK)
        else:                # local points sit at the left edge: label to the right
            a2.annotate(label, (x, v["acc"] * 100), textcoords="offset points", xytext=(9, 0),
                        ha="left", va="center", fontsize=8.5, color=INK)
    a2.set_xscale("log")
    from matplotlib.ticker import FixedLocator, FuncFormatter
    ticks = [floor] + [t for t in (0.01, 0.1, 1, 10) if t <= top_cost * 6]
    a2.xaxis.set_major_locator(FixedLocator(ticks))
    a2.xaxis.set_minor_locator(FixedLocator([]))
    a2.xaxis.set_major_formatter(FuncFormatter(lambda x, _: "free" if x == floor else f"${x:g}"))
    a2.set_xlim(floor * 0.6, max(v["cost_1k"] for v in priced.values()) * 6)
    lo = min(v["acc"] for v in priced.values()) * 100
    a2.set_ylim(max(0, lo - 10), 110)
    a2.set_yticks([t for t in range(0, 101, 10) if t >= max(0, lo - 10)])
    a2.set_xlabel("Cost per 1,000 leads (USD, log scale)", color=INK_2, fontsize=9)
    a2.set_ylabel("Overall accuracy (%)", color=INK_2, fontsize=9)
    a2.set_title("Accuracy vs cost", loc="left", color=INK, fontsize=12, fontweight="bold")
    style(a2)
    a2.grid(axis="y", color=GRID, linewidth=0.8)
    for kind, c in KIND_COLORS.items():
        a2.scatter([], [], color=c, s=50, label=kind)
    a2.legend(frameon=False, loc="lower right", fontsize=9, labelcolor=INK_2)

    fig.tight_layout(w_pad=3)
    fig.savefig(path, dpi=160, facecolor=SURFACE)


def main() -> None:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "results/full-run.json")
    s = summarize(load(src))
    md = table(s)
    Path("results/summary.md").write_text(md + "\n")
    Path("results/summary.json").write_text(json.dumps(s, indent=2))
    chart(s, Path("results/chart.png"))
    print(md)
    for name, v in s.items():
        if v["fails"]:
            print(f"\n{name} failures (count across repeats): {v['fails']}")


if __name__ == "__main__":
    main()
