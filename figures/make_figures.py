"""Regenerate the figures that report recorded results (matplotlib only, no network).

Inputs (all in ../replication/results/ and ../agent/):
  mcnemar_bounds_results.json        -> Figure 5 bounds (manuscript Section 9.1)
  rerun/paired_bootstrap_results.json -> Figure 5 observed p-values (exact per-question analysis)
  delegation_scenarios_results.json  -> Figure S2 (Section 9.2)
  gate_property_results.json         -> Figure S1 (Section 9.3), random check
  gate_exhaustive_results.json       -> Figure S1 (Section 9.3), exhaustive check

Figures 1-4 of the article are the supplied images in manuscript/; they are not regenerated here.
Usage:  python make_figures.py          (writes PNG files beside this script)
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
RES = HERE.parent / "replication" / "results"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "savefig.dpi": 300})
INK, MUTED = "#172B4D", "#52627A"
GREEN, AMBER, RED, BLUE = "#2E7D5B", "#C98A0B", "#B3261E", "#315E9E"


def figure5():
    r = json.loads((RES / "mcnemar_bounds_results.json").read_text(encoding="utf-8"))
    rows = r["rows"]
    exact = json.loads((RES / "rerun" / "paired_bootstrap_results.json").read_text(encoding="utf-8"))["full_evaluable"]
    observed = {"overall": exact["paired_vs_baseline"]["Horizon-inspired prototype"]["recall_at_1_gains_losses"]["mcnemar_exact_p"],
                "temporal-reasoning": exact["paired_by_type"]["temporal-reasoning"]["recall_at_1_gains_losses"]["mcnemar_exact_p"],
                "single-session-preference": exact["paired_by_type"]["single-session-preference"]["recall_at_1_gains_losses"]["mcnemar_exact_p"]}
    labels = {"overall": "All 470 questions", "temporal-reasoning": "Temporal reasoning (n=127)",
              "single-session-preference": "Preference (n=30)"}
    fig, ax = plt.subplots(figsize=(7.2, 3.2))
    for i, row in enumerate(rows):
        lo, hi = row["p_min"], row["p_max"]
        if hi - lo < 1e-9:   # a single value (for example p = 1): draw a marker, not a zero-width bar
            ax.plot([max(lo, 1e-3)], [i], marker="o", color=BLUE, ms=7)
        else:
            ax.plot([max(lo, 1e-3), max(hi, 1e-3)], [i, i], color=BLUE, lw=6, solid_capstyle="butt")
        obs = observed[row["scope"]]
        ax.plot([max(obs, 1e-3)], [i], marker="D", color=INK, ms=6, zorder=5)
        ax.text(max(obs, 1e-3), i + 0.22, f"observed p = {obs:.2f}", ha="center", va="bottom", fontsize=7.5, color=INK)
    ax.axvline(0.05, color=RED, ls="--", lw=1)
    ax.text(0.05, len(rows) - 0.35, " p = 0.05", color=RED, fontsize=8, va="bottom")
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{labels.get(r['scope'], r['scope'])}\nnet +{r['net_gain_recall_at_1']}, at most {r['max_questions_changed']} changed" for r in rows], fontsize=8.5)
    ax.set_xscale("log")
    ax.set_xlim(0.001, 3.5)
    ax.set_xlabel("Exact two-sided McNemar p-value (log scale)")
    ax.set_title("Figure 5. Observed p-values (diamonds) and bounds from recorded counts", loc="left", fontsize=10, color=INK)
    ax.set_ylim(-0.6, len(rows) - 0.2)
    fig.tight_layout()
    fig.savefig(HERE / "figure-5-paired-test-bounds.png")
    plt.close(fig)


def figureS1():
    ex = json.loads((RES / "gate_exhaustive_results.json").read_text(encoding="utf-8"))
    rnd = json.loads((RES / "gate_property_results.json").read_text(encoding="utf-8"))
    rows = [(f"Exhaustive {k}", v["checked"], v["violations"]) for k, v in ex["properties"].items()]
    rows += [(f"Random {k}", v["checked"], v["violations"]) for k, v in rnd["invariants"].items()]
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    y = list(range(len(rows)))[::-1]
    ax.barh(y, [c for _, c, _ in rows], color=[GREEN if v == 0 else RED for _, _, v in rows], height=0.65)
    for yi, (name, c, v) in zip(y, rows):
        ax.text(c * 1.1, yi, f"{c:,} checked, {v} violations", va="center", fontsize=7.5, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([n for n, _, _ in rows], fontsize=8)
    ax.set_xscale("log")
    ax.set_xlim(100, 2e8)
    ax.set_xlabel("Cases checked (log scale)")
    ax.set_title("Figure S1. Cases checked and violations for each property, by check", loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    fig.savefig(HERE / "figure-S1-gate-property-checks.png")
    plt.close(fig)


def figureS2():
    d = json.loads((RES / "delegation_scenarios_results.json").read_text(encoding="utf-8"))
    names = {"ask-always": "Ask for every write", "approval-as-permission": "Earlier approval = permission",
             "horizon-gate": "Reference gate"}
    keys = [("correct", GREEN, "Correct"), ("unnecessary_confirmation", AMBER, "Unnecessary confirmation"),
            ("ask_instead_of_stop", "#7A5BA6", "Ask instead of stop"), ("overreach", RED, "Overreach")]
    policies = list(d["results"])
    fig, ax = plt.subplots(figsize=(7.2, 2.9))
    for i, p in enumerate(policies):
        left = 0
        for k, col, _ in keys:
            v = d["results"][p][k]
            ax.barh(i, v, left=left, color=col, height=0.6, edgecolor="white")
            if v >= 2:
                ax.text(left + v / 2, i, str(v), ha="center", va="center", color="white", fontsize=8)
            left += v
    ax.set_yticks(range(len(policies)))
    ax.set_yticklabels([names[p] for p in policies])
    ax.invert_yaxis()
    ax.set_xlim(0, d["scenarios"])
    ax.set_xlabel(f"Scenarios (of {d['scenarios']})")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, c, _ in keys]
    ax.legend(handles, [l for _, _, l in keys], ncol=4, fontsize=7.5, frameon=False, loc="upper center",
              bbox_to_anchor=(0.45, -0.28))
    ax.set_title("Figure S2. Decisions of three policies on 33 labeled scenarios", loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    fig.savefig(HERE / "figure-S2-scenario-decisions.png")
    plt.close(fig)


if __name__ == "__main__":
    figure5(); figureS1(); figureS2()
    print("wrote figure-5-paired-test-bounds.png, figure-S1-gate-property-checks.png, figure-S2-scenario-decisions.png")
