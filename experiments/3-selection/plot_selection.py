#!/usr/bin/env python3
"""
plot_selection.py — visualize cost/queue selection results.

Reads a selection-*.csv from results/ and renders, into img/:
  - cost experiment:  per-run cost scatter + mean bar, baseline vs min-cost,
    with the backend each run landed on annotated (shows baseline's spread /
    chance-expensive picks vs min-cost's flat floor).
  - queue experiment: per-run queue-at-submit + chosen backend, baseline vs
    min-queue (illustrative; queue is exogenous).

Usage:
  python3 plot_selection.py                       # newest selection-*.csv
  python3 plot_selection.py results/selection-cost-....csv
"""
import argparse
import csv
import glob
import os
import statistics as st
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

COLORS = {"baseline": "#6C5B9E", "min-cost": "#0E7C86", "min-queue": "#0E7C86"}
HERE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(HERE, "img")

# --- compact mode ----------------------------------------------------------
# Draw at the *final* printed size so nothing is downscaled by \includegraphics.
# A figure authored at 4.4in wide and placed in a 3.5in IEEE column shrinks to
# 80%, dragging every font with it; authoring at 3.5in keeps 7pt text at 7pt.
IEEE_COL_IN = 3.5      # IEEEtran conference \columnwidth = 252pt
COMPACT_H_IN = 2.9     # 2 stacked panels; tuned so the pair stays legible

COMPACT_RC = {
    "font.size": 7,
    "axes.labelsize": 7,
    "axes.titlesize": 7.5,
    "xtick.labelsize": 6.5,
    "ytick.labelsize": 6.5,
    "axes.linewidth": 0.6,
    "grid.linewidth": 0.4,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.major.size": 2.2,
    "ytick.major.size": 2.2,
    "xtick.major.pad": 2,
    "ytick.major.pad": 2,
    "axes.labelpad": 2,
    "axes.titlepad": 3,
    "savefig.pad_inches": 0.01,
}


def load(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _cost_series(rows):
    arms = ["baseline", "min-cost"]
    data = {a: [] for a in arms}
    landed = {a: {} for a in arms}
    for r in rows:
        a = r["arm"]
        if a not in data:
            continue
        c = fnum(r.get("realized_cost_usd"))
        if c is not None:
            data[a].append(c)
        b = r.get("realized_backend") or "?"
        landed[a][b] = landed[a].get(b, 0) + 1
    return arms, data, landed


def _queue_series(rows, metric="runtime"):
    arms = ["baseline", "min-queue"]
    key = {"depth": "queue_at_submit",
           "wait": "qpu_queue_wait_s",
           "runtime": "producer_wall_s"}.get(metric, "producer_wall_s")
    qd = {a: [] for a in arms}
    landed = {a: {} for a in arms}
    for r in rows:
        a = r["arm"]
        if a not in qd:
            continue
        v = fnum(r.get(key))
        if v is not None:
            qd[a].append(v)
        b = r.get("realized_backend") or "?"
        landed[a][b] = landed[a].get(b, 0) + 1
    return arms, qd, landed


def _panel_perrun_cost(ax, arms, data, rng):
    for i, a in enumerate(arms):
        v = data[a]
        if not v:
            continue
        xs = i + rng.uniform(-0.18, 0.18, size=len(v))
        ax.scatter(xs, v, color=COLORS[a], s=44, zorder=3, edgecolor="white", linewidth=0.6)
        ax.plot([i - 0.25, i + 0.25], [st.median(v)] * 2, color="black", lw=1.6, zorder=4)
    ax.set_xticks(range(len(arms)))
    ax.set_xticklabels(arms)
    ax.set_xlim(-0.6, len(arms) - 0.4)
    ax.set_ylabel("realized cost per run (USD)")
    ax.set_ylim(bottom=0)
    ax.set_title("Per-run cost  (bar = median)", fontsize=11)
    ax.grid(axis="y", alpha=0.3)


def _panel_mean_cost(ax, arms, data, landed, compact=False, annotate=True):
    for i, a in enumerate(arms):
        v = data[a]
        if not v:
            continue
        m = st.mean(v)
        s = st.stdev(v) if len(v) > 1 else 0
        ax.bar(i, m, width=0.55, yerr=s, capsize=3 if compact else 5,
               color=COLORS[a], alpha=0.85,
               error_kw=dict(ecolor="black", lw=0.8 if compact else 1.2))
        ax.text(i, m + s, f"${m:.3f}", ha="center", va="bottom",
                fontsize=6 if compact else 9, fontweight="bold")
        if annotate:
            items = [f"{k}×{n}" for k, n in sorted(landed[a].items())]
            ax.annotate("\n".join(items), xy=(i, 0), xycoords=("data", "axes fraction"),
                        xytext=(0, -26), textcoords="offset points",
                        ha="center", va="top", fontsize=6, color=COLORS[a])
    ax.set_xticks(range(len(arms)))
    ax.set_xticklabels(arms)
    ax.set_xlim(-0.6, len(arms) - 0.4)
    ax.set_ylabel("mean cost/run (USD)" if compact else "mean cost per run (USD)")
    ax.set_ylim(bottom=0)
    ax.set_title("Mean cost (± stdev)", fontsize=None if compact else 11)
    ax.grid(axis="y", alpha=0.3)
    if compact:
        ax.yaxis.set_major_locator(plt.MaxNLocator(4))
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)


def _panel_queue(ax, arms, qd, landed, rng, metric="runtime", compact=False, annotate=True):
    logscale = (metric in ("wait", "runtime"))
    for i, a in enumerate(arms):
        v = qd[a]
        if not v:
            continue
        xs = i + rng.uniform(-0.16, 0.16, size=len(v))
        yv = [max(x, 1.0) for x in v] if logscale else v   # avoid log(0)
        ax.scatter(xs, yv, color=COLORS[a], s=14 if compact else 50, zorder=3,
                   edgecolor="white", linewidth=0.4 if compact else 0.6)
        med = st.median(yv)
        ax.plot([i - 0.25, i + 0.25], [med] * 2, color="black",
                lw=1.0 if compact else 1.6, zorder=4)
    ax.set_xticks(range(len(arms)))
    ax.set_xticklabels(arms)
    ax.set_xlim(-0.6, len(arms) - 0.4)
    if annotate:
        for i, a in enumerate(arms):
            items = [f"{k}×{n}" for k, n in sorted(landed[a].items())]
            ax.annotate("\n".join(items), xy=(i, 0), xycoords=("data", "axes fraction"),
                        xytext=(0, -22), textcoords="offset points",
                        ha="center", va="top", fontsize=6, color=COLORS[a])
    if logscale:
        ax.set_yscale("log")
        if metric == "runtime":
            ax.set_ylabel("time to result (s)" if compact else "time to result (s, log)")
            ax.set_title("Time to result", fontsize=None if compact else 11)
        else:
            ax.set_ylabel("queue wait (s)" if compact else "queue wait at submit (s, log)")
            ax.set_title("Queue wait", fontsize=None if compact else 11)
    else:
        ax.set_ylim(bottom=0)
        ax.set_ylabel("queue depth at submit" if compact
                      else "chosen device queue depth at submit")
        ax.set_title("Queue depth at submit", fontsize=None if compact else 11)
    ax.grid(axis="y", alpha=0.3)
    if compact:
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)


def plot_combined(cost_rows, queue_rows, out, layout="row", queue_metric="runtime",
                  compact=False):
    """One 2-panel figure: mean cost | queue. layout='row' (1x2) or 'col' (2x1).
    queue_metric='depth' (queue_at_submit, committed) or 'wait'
    (realized qpu_queue_wait_s, log scale)."""
    c_arms, c_data, c_landed = _cost_series(cost_rows)
    q_arms, q_data, q_landed = _queue_series(queue_rows, queue_metric)
    rng = np.random.default_rng(0)

    # In compact mode the LaTeX \caption carries the title and the backend
    # breakdown, so neither is repeated inside the axes.
    annotate = not compact
    rc = COMPACT_RC if compact else {}
    with plt.rc_context(rc):
        if layout == "col":
            size = (IEEE_COL_IN, COMPACT_H_IN) if compact else (4.4, 8.0)
            fig, axes = plt.subplots(2, 1, figsize=size)
        else:
            size = (7.16, 2.5) if compact else (8.0, 4.4)
            fig, axes = plt.subplots(1, 2, figsize=size)
            fig.subplots_adjust(wspace=0.34)
        _panel_mean_cost(axes[0], c_arms, c_data, c_landed, compact, annotate)
        _panel_queue(axes[1], q_arms, q_data, q_landed, rng, queue_metric, compact, annotate)

        if not compact:
            fig.suptitle("Cost- and queue-aware selection", fontsize=12, fontweight="bold")
            rect = [0, 0.0, 1, 0.94] if layout == "row" else [0, 0.0, 1, 0.965]
            fig.tight_layout(rect=rect)
        else:
            fig.tight_layout(pad=0.25, h_pad=0.6, w_pad=0.8)
        for ext in ("png", "svg", "pdf"):
            p = os.path.splitext(out)[0] + "." + ext
            fig.savefig(p, dpi=300 if compact else 150, bbox_inches="tight")
            print(f"wrote {p}")
    plt.close(fig)


def _newest(kind):
    c = sorted(glob.glob(os.path.join(HERE, "results", f"selection-{kind}-*.csv")),
               key=os.path.getmtime)
    return c[-1] if c else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", default=None)
    ap.add_argument("--combined", choices=["row", "col", "both"], default=None,
                    help="render cost+queue as one 3-panel figure")
    ap.add_argument("--cost-csv", default=None, help="cost CSV for --combined")
    ap.add_argument("--queue-csv", default=None, help="queue CSV for --combined")
    ap.add_argument("--queue-metric", choices=["runtime", "wait", "depth"], default="runtime",
                    help="queue panel: total run time (default), queue wait, or depth at submit")
    ap.add_argument("--compact", action="store_true",
                    help="author at IEEE column width with small fonts; drops the "
                         "suptitle and in-axes backend breakdown (put them in the caption)")
    args = ap.parse_args()

    os.makedirs(IMG, exist_ok=True)

    if args.combined:
        cost_path = args.cost_csv or _newest("cost")
        queue_path = args.queue_csv or _newest("queue")
        if not cost_path or not queue_path:
            sys.exit("Need both a cost and a queue CSV in results/ for --combined.")
        cost_rows, queue_rows = load(cost_path), load(queue_path)
        layouts = ["row", "col"] if args.combined == "both" else [args.combined]
        for lay in layouts:
            suffix = "-compact" if args.compact else ""
            out = os.path.join(IMG, f"selection-combined-{lay}{suffix}.png")
            plot_combined(cost_rows, queue_rows, out, layout=lay,
                          queue_metric=args.queue_metric, compact=args.compact)
        return


if __name__ == "__main__":
    main()
