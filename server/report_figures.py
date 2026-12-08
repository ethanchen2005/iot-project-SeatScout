"""Make the report figures that are drawn from the recorded data.

Usage:  python report_figures.py [--db ../data/readings.db] [--labels ../data/labels.csv]
                                 [--out ../report/figures]
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # no window, files only
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from scipy import stats

import analyse

# --- STYLE ---
# Academic look: serif text, thin lines, light grid
plt.rcParams.update({
    "font.size": 9, "font.family": "serif", "mathtext.fontset": "dejavuserif",
    "axes.linewidth": 0.6, "axes.grid": True, "grid.color": "0.85", "grid.linewidth": 0.4,
    "xtick.direction": "in", "ytick.direction": "in", "legend.frameon": False,
})

# Colour-blind-safe palette (Okabe-Ito)
BLUE, RED, GREEN = "#0072B2", "#D55E00", "#009E73"
GREY, INK = "#8C8C8C", "#222222"

SEATED = dict(color="#DCEAF5", lw=0)                                # ground truth: seated
BAG = dict(facecolor="none", edgecolor=GREY, hatch="////", lw=0)    # ground truth: bag only
STATE_LEVEL = {"ABSENT": 0, "OBJECT": 1, "PRESENT": 2}
COLUMN_WIDTH = 3.45   # inches, one report column


# --- HELPERS ---
def shade(axes, data, x, styles):
    """Shade the background where the ground truth matches each style."""
    for ax in axes:
        for truth, style in styles.items():
            ax.fill_between(x, 0, 1, where=(data.truth == truth).values,
                            transform=ax.get_xaxis_transform(), step="post", zorder=0, **style)
        ax.set_axisbelow(True)


def save(fig, out, name):
    """Save as PDF (for LaTeX) and PNG."""
    fig.savefig(out / f"{name}.pdf")
    fig.savefig(out / f"{name}.png", dpi=300)
    plt.close(fig)


def panel_tag(ax, tag):
    """(a), (b), ... in the top-left corner."""
    ax.text(0.01, 0.97, f"({tag})", transform=ax.transAxes, ha="left", va="top", fontsize=8,
            bbox=dict(facecolor="white", edgecolor="none", pad=0.5))


def line(color, label, lw=1, ls="-"):
    """Legend entry for a line."""
    return Line2D([], [], color=color, lw=lw, ls=ls, label=label)


# --- TRADE-OFF: FALSE RELEASES VS. DELAY ---
def tradeoff(telemetry, labels, out):
    labelled = telemetry[telemetry.truth.notna()]
    truth = labelled.truth.map(analyse.PRESENCE_OF)
    points = []
    for hold in range(1, 9):
        states = analyse.replay(telemetry.target_ratio.fillna(0), hold)
        shown = states[labelled.index]
        false_releases = analyse.count_false_releases(shown, truth)
        delays = analyse.release_delays(labels, telemetry, states)
        points.append((hold * analyse.WINDOW_S, np.mean(delays), false_releases))

    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH, 1.9))
    confirm, delay, false_rel = zip(*points)
    ax.plot(delay, false_rel, "o-", color=BLUE, ms=3.5)
    for c, x, y in points:
        ax.annotate(f"{c} s", (x, y), xytext=(4, 3), textcoords="offset points", fontsize=8)

    # Ring around the setting used in the firmware
    final = confirm.index(analyse.ABSENT_HOLD * analyse.WINDOW_S)
    ax.plot(delay[final], false_rel[final], "o", ms=9, mfc="none", mec=RED, mew=1.3)
    ax.margins(x=0.08, y=0.14)
    ax.set_xlabel("Mean release delay after leaving (s)")
    ax.set_ylabel("False releases")
    fig.tight_layout(pad=0.3)
    save(fig, out, "tradeoff")


# --- TIMELINE OF ONE BENCH SESSION ---
def timeline(telemetry, out, boot=666268993, end_s=7600):
    ratio = telemetry.target_ratio.fillna(0)
    baseline = analyse.replay(ratio, 1)
    final = analyse.replay(ratio, analyse.ABSENT_HOLD)
    data = telemetry[(telemetry.boot == boot) & (telemetry.uptime_s <= end_s)]
    minutes = data.uptime_s / 60
    to_level = {"ABSENT": 0, "PRESENT": 1}

    fig, ax = plt.subplots(3, 1, figsize=(COLUMN_WIDTH, 3.3), sharex=True,
                           gridspec_kw={"height_ratios": [1.3, 1.1, 0.9]})
    # (a) radar energies
    ax[0].plot(minutes, data.mov_e, color=GREEN, lw=0.5)
    ax[0].plot(minutes, data.sta_e, color=BLUE, lw=0.7)
    ax[0].set_ylabel("Energy")

    # (b) nearest target and the seat range
    ax[1].plot(minutes, data.near_cm, color=INK, lw=0.6)
    ax[1].axhline(analyse.SEAT_RANGE_CM, color=GREY, ls="--", lw=0.9)
    ax[1].text(minutes.iloc[-1], analyse.SEAT_RANGE_CM - 15, f"{analyse.SEAT_RANGE_CM} cm gate",
               ha="right", va="top", fontsize=7.5,
               bbox=dict(facecolor="white", edgecolor="none", pad=0.5))
    ax[1].set_ylabel("Nearest (cm)")
    ax[1].set_ylim(0, 600)

    # (c) baseline vs. final state (baseline lifted slightly so both lines show)
    ax[2].step(minutes, baseline[data.index].map(to_level) + 0.05, where="post", color=RED, lw=0.7)
    ax[2].step(minutes, final[data.index].map(to_level), where="post", color=INK, lw=1.0)
    ax[2].set_yticks([0, 1], ["ABSENT", "PRESENT"], fontsize=8)
    ax[2].set_ylim(-0.3, 1.35)
    ax[2].set_xlabel("Node uptime (min)")

    shade(ax, data, minutes, {"PRESENT": SEATED})
    for a, tag in zip(ax, "abc"):
        panel_tag(a, tag)
    handles = [line(BLUE, "(a) stationary energy", lw=0.8),
               line(GREEN, "(a) moving energy", lw=0.8),
               line(RED, "(c) baseline, 5 s"),
               line(INK, "(c) 20 s confirmation"),
               Patch(color=SEATED["color"], label="seated (ground truth)")]
    fig.legend(handles=handles, loc="upper center", ncol=2, fontsize=7.5,
               bbox_to_anchor=(0.55, 1.0), handlelength=1.5, columnspacing=0.8)
    fig.tight_layout(pad=0.3, h_pad=0.2, rect=(0, 0, 1, 0.84))
    save(fig, out, "timeline")


# --- WITHDRAWN LIGHT RULE ---
def light_failure(telemetry, out, day=2, start_h=11 + 50 / 60, end_h=13 + 56 / 60):
    in_span = ((telemetry.day == day)
               & (telemetry.tod_s >= start_h * 3600)
               & (telemetry.tod_s <= end_h * 3600))
    data = telemetry[in_span]
    hours = data.tod_s / 3600

    fig, ax = plt.subplots(2, 1, figsize=(COLUMN_WIDTH, 2.75), sharex=True,
                           gridspec_kw={"height_ratios": [2, 1]})
    ax[0].plot(hours, data.lux, color=BLUE, lw=0.7)
    ax[0].plot(hours, 1.2 * data.lux_ref, color=RED, lw=0.9, ls="--")  # rule threshold
    ax[0].set_ylabel("Illuminance (lx)")
    ax[1].step(hours, data.presence.map(STATE_LEVEL), where="post", color=INK, lw=0.9)
    ax[1].set_yticks(list(STATE_LEVEL.values()), list(STATE_LEVEL.keys()), fontsize=8)
    ax[1].set_ylim(-0.4, 2.4)
    ax[1].set_xlabel("Time of day (h)")
    ax[1].set_ylabel("Rule output", fontsize=8)

    shade(ax, data, hours, {"OBJECT": BAG})
    handles = [line(BLUE, "light under tabletop", lw=0.8),
               line(RED, r"threshold $1.2\,L_\mathrm{ref}$", lw=0.9, ls="--"),
               Patch(label="bag only (ground truth)", **BAG)]
    fig.legend(handles=handles, loc="upper center", ncol=2, fontsize=8,
               bbox_to_anchor=(0.55, 1.0), handlelength=1.6, columnspacing=1.0)
    fig.tight_layout(pad=0.3, h_pad=0.2, rect=(0, 0, 1, 0.86))
    save(fig, out, "light_failure")


# --- FEATURE DISTRIBUTIONS ---
def distributions(telemetry, out):
    """Seated vs. not-seated histograms, with the two-sample KS statistic D."""
    labelled = telemetry[telemetry.truth.notna()]
    seated = labelled.truth.map(analyse.PRESENCE_OF) == "PRESENT"
    panels = [("target_ratio", "Target ratio", (0, 1)),
              ("sta_e", "Still energy", (0, 100)),
              ("near_cm", "Nearest (cm)", (0, 600))]

    fig, ax = plt.subplots(1, 3, figsize=(COLUMN_WIDTH, 1.7), sharey=False)
    for a, (col, label, limits) in zip(ax, panels):
        yes = labelled.loc[seated, col].dropna().clip(*limits)
        no = labelled.loc[~seated, col].dropna().clip(*limits)
        bins = np.linspace(*limits, 21)
        # Filled area plus outline for each group
        a.hist(yes, bins=bins, density=True, histtype="stepfilled", color=BLUE, alpha=0.18, lw=0)
        a.hist(no, bins=bins, density=True, histtype="stepfilled", color=RED, alpha=0.18, lw=0)
        a.hist(yes, bins=bins, density=True, histtype="step", color=BLUE, lw=1.0)
        a.hist(no, bins=bins, density=True, histtype="step", color=RED, lw=1.0, ls="--")
        ks = stats.ks_2samp(yes, no).statistic
        a.set_title(f"$D$ = {ks:.2f}", fontsize=8, pad=2)
        a.set_xlabel(label, fontsize=8)
        a.set_yticks([])
        a.tick_params(labelsize=7)
    ax[0].set_ylabel("Density", fontsize=8)

    handles = [line(BLUE, "seated"), line(RED, "not seated", ls="--")]
    fig.legend(handles=handles, loc="upper center", ncol=2, fontsize=7.5, bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(pad=0.3, w_pad=0.4, rect=(0, 0, 1, 0.88))
    save(fig, out, "distributions")


# --- FUSION MODEL WEIGHTS ---
def fusion_weights(telemetry, out, train_days=(0,)):
    """Standardised logistic-regression weights of the two multi-feature models."""
    names = {"target_ratio": "target ratio", "sta_e": "stationary energy",
             "mov_e": "moving energy", "near_cm": "nearest distance",
             "sta_e_seat": "stationary energy (seat)", "mov_e_seat": "moving energy (seat)"}
    train = telemetry.truth.notna() & telemetry.day.isin(train_days)
    y = (telemetry.truth.map(analyse.PRESENCE_OF) == "PRESENT").astype(float)
    sets = {k: v for k, v in analyse.FUSION_SETS.items() if len(v) > 1}

    fig, ax = plt.subplots(len(sets), 1, figsize=(COLUMN_WIDTH, 2.1), sharex=True,
                           gridspec_kw={"height_ratios": [len(v) for v in sets.values()]})
    for a, (title, features) in zip(ax, sets.items()):
        Z = analyse.standardise(telemetry, features, train)
        weights = analyse.fit_logistic(Z[train.values], y[train].values)[1:]  # without bias
        rows = np.arange(len(features))[::-1]
        a.barh(rows, weights, color=[BLUE if w > 0 else RED for w in weights], height=0.6)
        a.set_yticks(rows, [names[f] for f in features], fontsize=8)
        a.axvline(0, color="k", lw=0.6)
        a.set_title(title, fontsize=8, pad=2, loc="left")
        a.grid(axis="y", visible=False)
    ax[-1].set_xlabel("Standardised weight")
    fig.tight_layout(pad=0.3, h_pad=0.4)
    save(fig, out, "fusion_weights")


# --- CONFUSION MATRICES ---
def confusion(telemetry, out):
    """Window-level confusion matrices of the baseline and the final 20 s confirmation."""
    labelled = telemetry[telemetry.truth.notna()]
    truth = labelled.truth.map(analyse.PRESENCE_OF).replace({"OBJECT": "ABSENT"})
    baseline = np.where(telemetry.target_ratio > 0.5, "PRESENT", "ABSENT")
    methods = {
        "Baseline (5 s)": pd.Series(baseline, index=telemetry.index),
        "20 s confirmation": analyse.replay(telemetry.target_ratio.fillna(0), analyse.ABSENT_HOLD),
    }
    classes = ["PRESENT", "ABSENT"]

    fig, ax = plt.subplots(1, 2, figsize=(COLUMN_WIDTH, 2.0))
    for a, (title, states) in zip(ax, methods.items()):
        shown = states[labelled.index].replace({"OBJECT": "ABSENT"})
        counts = np.array([[((truth == t) & (shown == s)).sum() for s in classes] for t in classes])
        share = counts / counts.sum(axis=1, keepdims=True)  # share of each true row
        a.imshow(share, cmap="Blues", vmin=0, vmax=1.25)
        for i in range(2):
            for j in range(2):
                colour = "white" if share[i, j] > 0.6 else INK
                a.text(j, i, f"{counts[i, j]}\n{share[i, j]:.1%}", ha="center", va="center",
                       fontsize=7.5, color=colour)
        a.set_xticks([0, 1], ["seated", "empty"], fontsize=8)
        a.set_yticks([0, 1], ["seated", "empty"] if a is ax[0] else ["", ""], fontsize=8)
        a.set_xlabel("Shown", fontsize=8)
        a.set_title(title, fontsize=8, pad=2)
        a.grid(False)
        a.tick_params(length=0)
    ax[0].set_ylabel("True", fontsize=8)
    fig.tight_layout(pad=0.3, w_pad=0.6)
    save(fig, out, "confusion")


# --- MAIN ---
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="../data/readings.db")
    parser.add_argument("--labels", default="../data/labels.csv")
    parser.add_argument("--out", default="../report/figures")
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    _, telemetry, _ = analyse.load(args.db, None)
    analyse.add_features(telemetry)
    labels = analyse.attach_truth(telemetry, Path(args.labels))

    tradeoff(telemetry, labels, out)
    timeline(telemetry, out)
    light_failure(telemetry, out)
    distributions(telemetry, out)
    fusion_weights(telemetry, out)
    confusion(telemetry, out)
    print(f"Wrote figures to {out}")


if __name__ == "__main__":
    main()
