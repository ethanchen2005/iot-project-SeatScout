"""Analysis of the recorded seat data.

Usage:  python analyse.py [--db data/readings.db] [--labels data/labels.csv]
                          [--node seat01] [--after DAY:HH:MM] [--before DAY:HH:MM]
                          [--train-days 0]

Writes telemetry.csv, events.csv, summary.md and figures/*.png next to the database.
Sections: 1 data quality, 2 labelled sessions, 2b radar feature fusion,
3 usage patterns.
"""
import argparse
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # no window, files only
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

# --- SETTINGS (must match the firmware) ---
WINDOW_S = 5          # one telemetry message every 5 s
SEAT_RANGE_CM = 150
ABSENT_HOLD = 4       # windows before ABSENT: 4 x 5 s = 20 s

# Withdrawn radar + light rule (light sensor under the tabletop)
FUSION_ABSENT_HOLD = 2   # 10 s
OBJECT_HOLD = 12         # 60 s
UNSHADE_RATIO = 1.2      # light this much above the seated level = seat uncovered

# Label -> seated or not (OBJECT and BEHIND both mean "no person at the seat")
PRESENCE_OF = {
    "PRESENT": "PRESENT",
    "ABSENT": "ABSENT",
    "OBJECT": "ABSENT",
    "BEHIND": "ABSENT",
}
TRUTHS = list(PRESENCE_OF)
TWO_STATES = ["PRESENT", "ABSENT"]
THREE_STATES = ["PRESENT", "ABSENT", "OBJECT"]

FEATURES = ["target_ratio", "sta_e", "mov_e", "near_cm", "lux_rel", "temp_c", "rh_pct"]
COLOURS = {
    "PRESENT": "tab:red",
    "ABSENT": "tab:green",
    "OBJECT": "tab:orange",
    "BEHIND": "tab:blue",
}

# Feature sets compared in section 2b
FUSION_SETS = {
    "Target flag only": ["target_ratio"],
    "Flag + energies + distance": ["target_ratio", "sta_e", "mov_e", "near_cm"],
    "Flag + seat-zone energies": ["target_ratio", "sta_e_seat", "mov_e_seat"],
}

report_lines = []  # everything printed, saved as summary.md at the end


# --- OUTPUT HELPERS ---
def say(text=""):
    """Print a line and keep it for summary.md."""
    print(text)
    report_lines.append(text)


def fmt_s(seconds):
    if seconds is None:
        return "missed"
    return f"{seconds:.0f} s"


def table_row(cells):
    """One Markdown table row."""
    return "| " + " | ".join(str(c) for c in cells) + " |"


def table_header(names):
    say(table_row(names))
    say("|" + "---|" * len(names))


def precision_recall(per_class, name):
    precision, recall = per_class[name]
    return f"{precision:.2f} / {recall:.2f}"


def clock(seconds):
    """Seconds since midnight -> "HH:MM"."""
    if pd.isna(seconds):
        return "--"
    hours = int(seconds // 3600)
    minutes = int(seconds % 3600 // 60)
    return f"{hours:02d}:{minutes:02d}"


# --- LOADING AND FEATURES ---
def load(db_path, node):
    """Read both tables for one seat (the most common one if node is None)."""
    db = sqlite3.connect(db_path)
    telemetry = pd.read_sql("SELECT * FROM telemetry ORDER BY id", db)
    events = pd.read_sql("SELECT * FROM event ORDER BY id", db)
    if not node:
        node = telemetry.node.mode()[0]

    telemetry = telemetry[telemetry.node == node].reset_index(drop=True)
    events = events[events.node == node].reset_index(drop=True)

    # Older databases had no receipt time
    for table in (telemetry, events):
        for col in ("day", "tod_s"):
            if col not in table:
                table[col] = np.nan
    return node, telemetry, events


def add_features(telemetry):
    # Nearest target (the radar reports one moving and one still distance)
    telemetry["near_cm"] = telemetry[["mov_cm", "sta_cm"]].min(axis=1)

    # Energies only when their target is inside the seat zone, like the firmware
    still_in_seat = telemetry.sta_cm <= SEAT_RANGE_CM
    moving_in_seat = telemetry.mov_cm <= SEAT_RANGE_CM
    telemetry["sta_e_seat"] = telemetry.sta_e.where(still_in_seat, 0.0)
    telemetry["mov_e_seat"] = telemetry.mov_e.where(moving_in_seat, 0.0)

    # Light compared with the empty desk, so daylight changes cancel out.
    # Empty level = high value (90th pct) of the ABSENT windows in the last 30 min.
    empty_lux = telemetry.lux.where(telemetry.presence == "ABSENT")
    last_30_min = empty_lux.rolling(360, min_periods=6)
    empty_level = last_30_min.quantile(0.9).ffill()
    telemetry["lux_rel"] = telemetry.lux / empty_level

    # Humidity / temperature minus the slow room trend (1 h running median)
    for col in ("rh_pct", "temp_c"):
        trend = telemetry[col].rolling(720, min_periods=12).median()
        telemetry[col + "_dev"] = telemetry[col] - trend

    # Continuous receipt time in seconds
    telemetry["t_s"] = telemetry.day * 86400 + telemetry.tod_s


def windows_in(telemetry, label):
    """Mask of telemetry windows that lie completely inside one labelled interval."""
    same_boot = telemetry.boot == label.boot
    window_start = telemetry.uptime_s - WINDOW_S
    after_start = window_start >= label.start_s
    before_end = telemetry.uptime_s <= label.end_s
    return same_boot & after_start & before_end


def attach_truth(telemetry, labels_path):
    """Add a truth column; return only the labels that cover analysed data."""
    telemetry["truth"] = None
    if not labels_path or not labels_path.exists():
        return pd.DataFrame()

    labels = pd.read_csv(labels_path)
    used = []
    for label in labels.itertuples():
        inside = windows_in(telemetry, label)
        telemetry.loc[inside, "truth"] = label.truth
        used.append(inside.any())
    return labels[used].reset_index(drop=True)


# --- 1. DATA QUALITY ---
def count_lost(messages):
    """Messages missing from the sequence numbers, counted per boot."""
    lost = 0
    for _, group in messages.groupby("boot"):
        expected = group.seq.max() - group.seq.min() + 1
        lost += int(expected - len(group))
    return lost


def quality(telemetry, events):
    say("## 1. Data quality\n")
    columns = ["boot", "seq"]
    messages = pd.concat([telemetry[columns], events[columns]])
    received = len(messages)
    lost = count_lost(messages)
    sent = received + lost
    delivered_pct = 100 * received / sent
    hours = len(telemetry) * WINDOW_S / 3600
    restarts = messages.boot.nunique() - 1

    say(f"- Telemetry windows: {len(telemetry)} ({hours:.1f} h), "
        f"events: {len(events)}, node restarts: {restarts}")
    say(f"- Delivered {received} of {sent} messages ({delivered_pct:.2f} %), "
        f"lost {lost} (sequence gaps)")
    say(f"- Windows without radar reports: {(telemetry.frames == 0).sum()}")

    sensors = {
        "lux": "BH1750 illuminance",
        "temp_c": "DHT11 temperature",
        "rh_pct": "DHT11 humidity",
    }
    for col, name in sensors.items():
        missing = telemetry[col].isna()
        say(f"- Invalid {name}: {missing.sum()} ({100 * missing.mean():.1f} %)")

    if telemetry.day.notna().any():
        days = int(telemetry.day.max() - telemetry.day.min()) + 1
        say(f"- Days covered: {days}")

    shares = telemetry.presence.value_counts(normalize=True)
    parts = [f"{state} {share:.1%}" for state, share in shares.items()]
    say("- Time share of estimated states: " + ", ".join(parts))
    say()


# --- 2. LABELLED SESSIONS ---
def replay(ratio, absent_hold):
    """Replay the firmware rule per 5 s window.

    PRESENT as soon as most frames have a target,
    ABSENT only after absent_hold windows in a row without.
    """
    state = "ABSENT"
    run = 0        # windows in a row that disagree with the state
    states = []
    for value in ratio:
        raw = "PRESENT" if value > 0.5 else "ABSENT"
        if raw == state:
            run = 0
        else:
            run += 1
            if raw == "PRESENT" or run >= absent_hold:
                state = raw
                run = 0
        states.append(state)
    return pd.Series(states, index=ratio.index)


def replay_fused(telemetry, alpha=0.1):
    """Replay the withdrawn radar + light rule.

    When the radar loses the person, the seat becomes ABSENT only if the light
    also rises above the seated level; otherwise it becomes OBJECT (belongings).
    """
    states = []
    boot = None
    for row in telemetry[["boot", "target_ratio", "lux"]].itertuples(index=False):
        if row.boot != boot:  # node restarted: start again
            boot = row.boot
            state = "ABSENT"
            seated_lux = np.nan   # light level learnt while the seat is occupied
            lost = 0              # windows without a radar target
            uncovered_run = 0     # windows with the light above the seated level

        target = row.target_ratio > 0.5
        has_lux = pd.notna(row.lux)
        if target and state == "PRESENT" and has_lux:
            if np.isnan(seated_lux):
                seated_lux = row.lux
            else:
                seated_lux = (1 - alpha) * seated_lux + alpha * row.lux

        uncovered = (not has_lux
                     or np.isnan(seated_lux)
                     or row.lux > UNSHADE_RATIO * seated_lux)
        lost = 0 if target else lost + 1
        uncovered_run = uncovered_run + 1 if uncovered else 0

        long_enough = lost >= FUSION_ABSENT_HOLD and uncovered_run >= FUSION_ABSENT_HOLD
        if target:
            state = "PRESENT"
        elif uncovered and long_enough:
            state = "ABSENT"
        elif not uncovered and state == "PRESENT" and lost >= OBJECT_HOLD:
            state = "OBJECT"
        states.append(state)
    return pd.Series(states, index=telemetry.index)


def scores(truth, shown, classes):
    """Confusion matrix, accuracy and (precision, recall) per class."""
    table = pd.crosstab(truth, shown)
    confusion = table.reindex(index=classes, columns=classes + ["UNKNOWN"],
                              fill_value=0)
    correct = sum(confusion.loc[c, c] for c in classes)
    total = max(confusion.values.sum(), 1)
    accuracy = correct / total

    per_class = {}
    for c in classes:
        hits = confusion.loc[c, c]
        shown_as_c = max(confusion[c].sum(), 1)
        truly_c = max(confusion.loc[c].sum(), 1)
        per_class[c] = (hits / shown_as_c, hits / truly_c)  # precision, recall
    return confusion, accuracy, per_class


def count_false_releases(shown, truth, object_counts=False):
    """Times the seat stopped showing PRESENT while the person was still seated."""
    if object_counts:
        released = shown != "PRESENT"
    else:
        released = shown == "ABSENT"
    was_present = shown.shift() == "PRESENT"
    still_seated = truth == "PRESENT"
    return int((released & was_present & still_seated).sum())


def count_changes(states):
    return int((states != states.shift()).sum() - 1)


def transition_latency(labels, telemetry, states):
    """Delay from each labelled change of presence to the first window showing it.

    Only changes where two labels join are used; a gap between labels means
    the exact change time is not known.
    """
    delays = []
    labels = labels.assign(p=labels.truth.map(PRESENCE_OF))
    pairs = zip(labels.itertuples(), labels.iloc[1:].itertuples())
    for before, after in pairs:
        if before.boot != after.boot or before.p == after.p:
            continue
        if abs(after.start_s - before.end_s) > 1:
            continue

        same_boot = telemetry.boot == after.boot
        in_label = ((telemetry.uptime_s >= after.start_s)
                    & (telemetry.uptime_s <= after.end_s))
        showing_new = states == after.p
        hits = telemetry[same_boot & in_label & showing_new]

        delay = None
        if len(hits):
            delay = hits.uptime_s.iloc[0] - after.start_s
        name = f"{before.p}->{after.p} at {after.start_s:.0f} s"
        delays.append((name, delay))
    return delays


def release_delays(labels, telemetry, states):
    """Delays of the PRESENT -> ABSENT changes only (missed ones left out)."""
    delays = []
    for name, delay in transition_latency(labels, telemetry, states):
        if name.startswith("PRESENT->ABSENT") and delay is not None:
            delays.append(delay)
    return delays


def mean_or_nan(values):
    return np.mean(values) if values else np.nan


def feature_table(labelled):
    say("### Feature distributions and separability (seated vs. not seated)\n")
    say("| Feature | " + " | ".join(f"median {t}" for t in TRUTHS) + " | KS D | p |")
    say("|---|" + "---|" * (len(TRUTHS) + 2))

    seated = labelled.truth.map(PRESENCE_OF) == "PRESENT"
    for feature in FEATURES:
        yes = labelled.loc[seated, feature].dropna()
        no = labelled.loc[~seated, feature].dropna()
        if len(yes) > 1 and len(no) > 1:
            d, p = stats.ks_2samp(yes, no)  # two-sample KS statistic
        else:
            d, p = np.nan, np.nan

        medians = []
        for truth in TRUTHS:
            median = labelled.loc[labelled.truth == truth, feature].median()
            medians.append(f"{median:.2f}")
        say(f"| {feature} | {' | '.join(medians)} | {d:.2f} | {p:.1e} |")
    say("\nKS D near 1: the feature separates seated from not seated well; "
        "near 0: it does not.\n")


def seat_range_check(labelled):
    """Compare the nearest distance when seated with someone sitting behind."""
    seated = labelled.loc[labelled.truth == "PRESENT", "near_cm"]
    behind = labelled.loc[labelled.truth == "BEHIND", "near_cm"]
    if len(seated) == 0 or len(behind) == 0:
        return

    seated_far = seated.quantile(0.95)
    behind_near = behind.quantile(0.05)
    if seated_far < behind_near:
        middle = (seated_far + behind_near) / 2
        verdict = f"suggested seat range {middle:.0f} cm"
    else:
        verdict = ("the distributions overlap, so distance alone cannot separate "
                   "them; change the mounting angle")
    say("### Seat-range calibration\n")
    say(f"- Seated: 95th percentile of nearest distance {seated_far:.0f} cm; "
        f"person behind: 5th percentile {behind_near:.0f} cm; "
        f"{verdict} (current {SEAT_RANGE_CM} cm)\n")


def interval_table(telemetry, labels):
    """Per label: nearest distance and share shown PRESENT (calibration protocol)."""
    say("### Per labelled interval\n")
    table_header(["Start (time of day)", "Truth", "Duration",
                  "Nearest target cm: median (5th-95th pct)", "Shown PRESENT"])
    for label in labels.itertuples():
        windows = telemetry[windows_in(telemetry, label)]
        if len(windows) == 0:
            continue
        near = windows.near_cm
        minutes = len(windows) * WINDOW_S / 60
        low, high = near.quantile(0.05), near.quantile(0.95)
        spread = f"{near.median():.0f} ({low:.0f}-{high:.0f})"
        shown_present = (windows.presence == "PRESENT").mean()
        say(table_row([clock(windows.tod_s.iloc[0]), label.truth, f"{minutes:.1f} min",
                       spread, f"{shown_present:.0%}"]))
    say()


def method_states(telemetry):
    """Every method, replayed on the same data."""
    ratio = telemetry.target_ratio.fillna(0)
    baseline = np.where(telemetry.target_ratio > 0.5, "PRESENT", "ABSENT")
    return {
        "Baseline: target ratio > 0.5": pd.Series(baseline, index=telemetry.index),
        "Radar, 10 s confirmation": replay(ratio, 2),
        "Radar, 20 s confirmation (final)": replay(ratio, ABSENT_HOLD),
        "Radar + light rule (withdrawn)": replay_fused(telemetry),
    }


def to_two_states(states):
    return states.replace({"OBJECT": "ABSENT"})


def compare_methods(labelled, methods):
    say("### Methods compared (window-level replays on the same data)\n")
    truth2 = labelled.truth.map(PRESENCE_OF)                 # seated / not seated
    truth3 = labelled.truth.replace({"BEHIND": "ABSENT"})    # with OBJECT
    true_changes = count_changes(truth2)

    table_header(["Method", "Accuracy (seated / not)",
                  "PRESENT P / R", "ABSENT P / R",
                  "False releases", "State changes",
                  "3-state accuracy", "OBJECT P / R"])
    confusions = {}
    for name, states in methods.items():
        shown = states[labelled.index]
        _, accuracy, per_class = scores(truth2, to_two_states(shown), TWO_STATES)
        confusion3, accuracy3, per_class3 = scores(truth3, shown, THREE_STATES)
        confusions[name] = confusion3

        false_releases = count_false_releases(shown, truth2, object_counts=True)
        changes = f"{count_changes(shown)} (true {true_changes})"
        say(table_row([name, f"{accuracy:.1%}",
                       precision_recall(per_class, "PRESENT"),
                       precision_recall(per_class, "ABSENT"),
                       false_releases, changes, f"{accuracy3:.1%}",
                       precision_recall(per_class3, "OBJECT")]))
    say("\nFalse release: the seat stops showing PRESENT while the person "
        "is still seated.\n")
    return confusions


def latency_list(telemetry, labels, methods):
    say("### Transition latency (5 s window resolution)\n")
    latencies = {}
    for name, states in methods.items():
        latencies[name] = transition_latency(labels, telemetry, to_two_states(states))

    changes = [change for change, _ in next(iter(latencies.values()))]
    for i, change in enumerate(changes):
        parts = []
        for name, delays in latencies.items():
            short_name = name.split(":")[0]
            parts.append(f"{short_name} {fmt_s(delays[i][1])}")
        say(f"- {change}: " + ", ".join(parts))


def confirmation_sweep(telemetry, labelled, labels):
    """Try ABSENT confirmation times from 5 s to 60 s on the same data."""
    say("\n### ABSENT confirmation sweep (window-level replay)\n")
    table_header(["Confirmation", "Accuracy", "False releases", "Mean release delay"])
    truth2 = labelled.truth.map(PRESENCE_OF)
    ratio = telemetry.target_ratio.fillna(0)
    sweep = []
    for hold in range(1, 13):
        states = replay(ratio, hold)
        shown = states[labelled.index]
        _, accuracy, _ = scores(truth2, shown, TWO_STATES)
        false_releases = count_false_releases(shown, truth2)
        mean_delay = mean_or_nan(release_delays(labels, telemetry, states))
        seconds = hold * WINDOW_S
        sweep.append((seconds, accuracy, false_releases, mean_delay))
        say(f"| {seconds} s | {accuracy:.1%} | {false_releases} | {mean_delay:.0f} s |")
    say()
    return sweep


def labelled_sessions(telemetry, labels):
    say("## 2. Labelled sessions\n")
    labelled = telemetry[telemetry.truth.notna()].copy()
    counts = labelled.truth.value_counts()
    parts = [f"{truth} {n}" for truth, n in counts.items()]
    say(f"- Labelled windows: {len(labelled)} ({', '.join(parts)})\n")

    feature_table(labelled)
    seat_range_check(labelled)
    interval_table(telemetry, labels)

    methods = method_states(telemetry)
    confusions = compare_methods(labelled, methods)
    latency_list(telemetry, labels, methods)
    sweep = confirmation_sweep(telemetry, labelled, labels)
    return labelled, confusions, sweep


# --- 2b. RADAR FEATURE FUSION ---
def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def fit_logistic(X, y, ridge=1.0, iters=30):
    """Logistic regression with L2 penalty, fitted by Newton's method.

    Returns [bias, weight per feature]; the bias is not penalised.
    """
    X1 = np.c_[np.ones(len(X)), X]  # add a column of 1s for the bias
    weights = np.zeros(X1.shape[1])
    penalty = ridge * np.diag(np.r_[0, np.ones(X.shape[1])])
    for _ in range(iters):
        p = sigmoid(X1 @ weights)
        gradient = X1.T @ (p - y) + penalty @ weights
        hessian = (X1 * (p * (1 - p))[:, None]).T @ X1 + penalty
        weights -= np.linalg.solve(hessian, gradient)
    return weights


def standardise(telemetry, features, train):
    """Scale features with the training mean and SD; missing values become 0."""
    X = telemetry[features].astype(float).clip(upper=600)
    mean = X[train].mean()
    std = X[train].std().replace(0, 1)
    return ((X - mean) / std).fillna(0).values


def feature_fusion(telemetry, labels, train_days):
    say("## 2b. Radar feature fusion (logistic regression)\n")
    is_labelled = telemetry.truth.notna()
    in_train_days = telemetry.day.isin(train_days)
    train = is_labelled & in_train_days
    test = is_labelled & ~in_train_days
    if not train.any() or not test.any():
        say("- Needs labelled windows both in the training days and in other days.\n")
        return

    day_list = ", ".join(map(str, train_days))
    say(f"- Trained on day(s) {day_list} ({train.sum()} windows), tested on "
        f"the other labelled days ({test.sum()} windows). Features are standardised "
        f"with the training mean and SD; each window's probability then passes "
        f"through the same confirmation replay as the firmware.\n")

    seated = (telemetry.truth.map(PRESENCE_OF) == "PRESENT").astype(float)
    truth = telemetry.truth[test].map(PRESENCE_OF)
    test_boots = telemetry[test].boot.unique()
    test_labels = labels[labels.boot.isin(test_boots)]

    table_header(["Features", "Confirmation", "Accuracy", "PRESENT P / R",
                  "ABSENT P / R", "False releases", "Mean release delay"])
    all_weights = {}
    for name, features in FUSION_SETS.items():
        Z = standardise(telemetry, features, train)
        weights = fit_logistic(Z[train.values], seated[train].values)
        all_weights[name] = dict(zip(["bias"] + features, weights))
        prob = sigmoid(weights[0] + Z @ weights[1:])   # chance the seat is occupied
        prob = pd.Series(prob, index=telemetry.index)

        for hold in (2, ABSENT_HOLD):
            states = replay(prob, hold)
            shown = states[test]
            _, accuracy, per_class = scores(truth, shown, TWO_STATES)
            false_releases = count_false_releases(shown, truth)
            mean_delay = mean_or_nan(release_delays(test_labels, telemetry, states))
            say(table_row([name, f"{hold * WINDOW_S} s", f"{accuracy:.1%}",
                           precision_recall(per_class, "PRESENT"),
                           precision_recall(per_class, "ABSENT"),
                           false_releases, f"{mean_delay:.1f} s"]))

    say("\nStandardised weights (a larger magnitude means a larger influence "
        "on the decision):\n")
    for name, weights in all_weights.items():
        parts = [f"{feature} {w:+.2f}" for feature, w in weights.items()]
        say(f"- {name}: " + ", ".join(parts))
    say()


# --- 3. USAGE PATTERNS ---
def absence_episodes(events):
    """Seconds from the person last seen to the next PRESENT, per episode."""
    episodes = []
    start = None   # (boot, uptime when the person was last seen)
    for event in events.itertuples():
        if event.presence == "PRESENT":
            if start is not None and start[0] == event.boot:
                episodes.append(event.uptime_s - start[1])
            start = None
        elif event.presence in ("ABSENT", "OBJECT") and start is None:
            start = (event.boot, event.uptime_s - event.absent_s)
    return np.array(episodes, dtype=float)


def occupancy_by_hour(telemetry):
    """Share of windows PRESENT per hour of day (UNKNOWN left out)."""
    known = telemetry[telemetry.presence != "UNKNOWN"].copy()
    known["present"] = known.presence == "PRESENT"
    hour = known.tod_s // 3600
    return known.groupby(hour).present.mean()


def regular_grid(telemetry):
    """Presence and detrended climate on a regular 5 s time grid."""
    data = telemetry.dropna(subset=["t_s"]).copy()
    data["p"] = (data.presence == "PRESENT").astype(float)
    slot = (data.t_s // WINDOW_S) * WINDOW_S
    grid = data.groupby(slot)[["p", "rh_pct_dev", "temp_c_dev"]].mean()
    all_slots = np.arange(grid.index.min(), grid.index.max() + 1, WINDOW_S)
    return grid.reindex(all_slots)   # missing slots become NaN


def lagged_correlation(telemetry):
    """Correlation of presence with later humidity / temperature, 0-60 min lag."""
    grid = regular_grid(telemetry)
    lags = np.arange(0, 61, 2)  # minutes
    xcorr = {}
    for col in ("rh_pct_dev", "temp_c_dev"):
        values = []
        for minutes in lags:
            later = grid[col].shift(-int(minutes * 60 / WINDOW_S))
            # needs at least 10 min of overlapping data, otherwise NaN
            values.append(grid.p.corr(later, min_periods=120))
        xcorr[col] = np.array(values, dtype=float)
    return lags, xcorr


def usage(telemetry, events):
    say("## 3. Usage patterns\n")
    result = {"episodes": absence_episodes(events)}
    if len(result["episodes"]):
        minutes = result["episodes"] / 60
        parts = []
        for limit in (5, 15, 30):
            share = (minutes < limit).mean()
            parts.append(f"{share:.0%} shorter than {limit} min")
        say(f"- Absence episodes: {len(minutes)}, median {np.median(minutes):.1f} min; "
            + ", ".join(parts))

    if telemetry.tod_s.notna().any():
        hourly = occupancy_by_hour(telemetry)
        hourly_lux = telemetry.groupby(telemetry.tod_s // 3600).lux.mean()
        result["hourly"] = (hourly, hourly_lux)
        busiest = int(hourly.idxmax())
        say(f"- Most occupied hour: {busiest:02d}:00 "
            f"({hourly.max():.0%} of windows PRESENT)")

        lags, xcorr = lagged_correlation(telemetry)
        result["lags"] = lags
        result["xcorr"] = xcorr
        for col, name in (("rh_pct_dev", "humidity"), ("temp_c_dev", "temperature")):
            r = xcorr[col]
            if np.isfinite(r).any():
                best = int(np.nanargmax(np.abs(r)))
                say(f"- Presence vs. detrended {name}: strongest r = {r[best]:+.2f} "
                    f"at {lags[best]} min lag")
    say()
    return result


# --- FIGURES ---
def shade_truth(ax, x, truth):
    """Colour the background by the labelled state."""
    for state, colour in COLOURS.items():
        ax.fill_between(x, 0, 1, where=(truth == state).values, color=colour,
                        alpha=0.15, transform=ax.get_xaxis_transform(), step="post")


def plot_timeline(telemetry, labelled, figdir):
    """All signals over the labelled span (or everything), true state shaded."""
    level = {"ABSENT": 0, "OBJECT": 0.25, "UNKNOWN": 0.5, "PRESENT": 1}
    if len(labelled):
        span = telemetry.loc[labelled.index.min():labelled.index.max()]
    else:
        span = telemetry
    x = (span.uptime_s - span.uptime_s.iloc[0]) / 60

    fig, ax = plt.subplots(5, 1, sharex=True, figsize=(8, 9))
    ax[0].step(x, span.presence.map(level), where="post", color="k")
    ax[0].set_yticks([0, 0.25, 0.5, 1], ["ABSENT", "OBJECT", "UNKNOWN", "PRESENT"])
    ax[1].plot(x, span.sta_e, label="still energy")
    ax[1].plot(x, span.mov_e, label="moving energy")
    ax[1].plot(x, span.target_ratio * 100, "--", label="target ratio x100")
    ax[2].plot(x, span.near_cm)
    ax[2].axhline(SEAT_RANGE_CM, ls=":", c="grey")
    ax[2].set_ylabel("nearest cm")
    ax[3].plot(x, span.lux)
    ax[3].set_ylabel("lux")
    ax[4].plot(x, span.temp_c, label="temp C")
    ax[4].plot(x, span.rh_pct, label="RH %")
    ax[4].set_xlabel("minutes")
    for a in ax:
        shade_truth(a, x, span.truth)
    ax[1].legend(loc="upper right", fontsize=7)
    ax[4].legend(loc="upper right", fontsize=7)
    fig.tight_layout()
    fig.savefig(figdir / "timeline.png", dpi=200)


def plot_distributions(labelled, groups, figdir):
    fig, ax = plt.subplots(1, 4, figsize=(12, 3))
    for a, feature in zip(ax, ["target_ratio", "sta_e", "near_cm", "lux_rel"]):
        data = [labelled.loc[labelled.truth == t, feature].dropna() for t in groups]
        a.boxplot(data, tick_labels=groups)
        a.set_title(feature)
        a.tick_params(axis="x", rotation=45)
    fig.tight_layout()
    fig.savefig(figdir / "distributions.png", dpi=200)


def plot_scatter(labelled, groups, figdir):
    fig, a = plt.subplots(figsize=(4.5, 4))
    for state in groups:
        rows = labelled[labelled.truth == state]
        a.scatter(rows.target_ratio, rows.lux_rel, s=8, c=COLOURS[state],
                  label=state, alpha=0.6)
    a.set_xlabel("target ratio")
    a.set_ylabel("lux relative to empty seat")
    a.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(figdir / "scatter.png", dpi=200)


def plot_confusions(confusions, figdir):
    count = len(confusions)
    fig, ax = plt.subplots(1, count, figsize=(4 * count, 3.4))
    for a, (name, confusion) in zip(ax, confusions.items()):
        rows, cols = confusion.shape
        a.imshow(confusion.values, cmap="Blues")
        a.set_xticks(range(cols), confusion.columns, rotation=45)
        a.set_yticks(range(rows), confusion.index)
        for i in range(rows):
            for j in range(cols):
                a.text(j, i, confusion.values[i, j], ha="center", va="center")
        a.set_title(name, fontsize=8)
        a.set_xlabel("estimated")
    ax[0].set_ylabel("true")
    fig.tight_layout()
    fig.savefig(figdir / "confusion.png", dpi=200)


def plot_tradeoff(sweep, figdir):
    """False releases against release delay, one point per confirmation time."""
    confirm, _, false_releases, delay = zip(*sweep)
    fig, a = plt.subplots(figsize=(4.5, 3.5))
    a.plot(delay, false_releases, "o-")
    for c, d, f in zip(confirm, delay, false_releases):
        a.annotate(f"{c} s", (d, f), fontsize=7)
    a.set_xlabel("mean release delay (s)")
    a.set_ylabel("false releases")
    fig.tight_layout()
    fig.savefig(figdir / "tradeoff.png", dpi=200)


def plot_usage(use, figdir):
    """Occupancy by hour, absence durations and lagged correlation."""
    fig, ax = plt.subplots(1, 3, figsize=(12, 3.2))
    if "hourly" in use:
        occupancy, lux = use["hourly"]
        ax[0].bar(occupancy.index, occupancy.values * 100)
        ax[0].set_xlabel("hour of day")
        ax[0].set_ylabel("occupied %")
        ax[0].twinx().plot(lux.index, lux.values, "k.-", label="lux")
        for col, name in (("rh_pct_dev", "humidity"), ("temp_c_dev", "temperature")):
            ax[2].plot(use["lags"], use["xcorr"][col], label=name)
        ax[2].set_xlabel("lag after presence (min)")
        ax[2].set_ylabel("correlation r")
        ax[2].legend(fontsize=8)
    if len(use["episodes"]):
        minutes = np.sort(use["episodes"] / 60)
        share = np.arange(1, len(minutes) + 1) / len(minutes)   # cumulative share
        ax[1].step(minutes, share, where="post")
        ax[1].set_xscale("log")
        ax[1].set_xlabel("absence duration (min)")
        ax[1].set_ylabel("cumulative share")
    fig.tight_layout()
    fig.savefig(figdir / "usage.png", dpi=200)


def figures(telemetry, labelled, confusions, sweep, use, figdir):
    figdir.mkdir(exist_ok=True)
    plot_timeline(telemetry, labelled, figdir)
    if len(labelled):
        groups = [t for t in TRUTHS if (labelled.truth == t).any()]
        plot_distributions(labelled, groups, figdir)
        plot_scatter(labelled, groups, figdir)
        plot_confusions(confusions, figdir)
        plot_tradeoff(sweep, figdir)
    if "hourly" in use or len(use["episodes"]):
        plot_usage(use, figdir)
    plt.close("all")


# --- MAIN ---
def parse_args():
    default_db = Path(__file__).resolve().parent.parent / "data" / "readings.db"
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=default_db)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--node")
    parser.add_argument("--after",
                        help="DAY:HH:MM, analyse only data received from then on")
    parser.add_argument("--before",
                        help="DAY:HH:MM, analyse only data received before then")
    parser.add_argument("--train-days", default="0",
                        help="comma-separated days used to train the feature fusion")
    return parser.parse_args()


def cut_time(table, limit, keep_later):
    """Keep rows received after (or before) DAY:HH:MM."""
    day, hour, minute = (int(x) for x in limit.split(":"))
    cut = day * 86400 + hour * 3600 + minute * 60
    received = table.day * 86400 + table.tod_s
    keep = (received >= cut) == keep_later
    return table[keep].reset_index(drop=True)


def main():
    args = parse_args()
    out = args.db.resolve().parent

    node, telemetry, events = load(args.db, args.node)
    if args.after:
        telemetry = cut_time(telemetry, args.after, keep_later=True)
        events = cut_time(events, args.after, keep_later=True)
    if args.before:
        telemetry = cut_time(telemetry, args.before, keep_later=False)
        events = cut_time(events, args.before, keep_later=False)
    telemetry.to_csv(out / "telemetry.csv", index=False)
    events.to_csv(out / "events.csv", index=False)

    add_features(telemetry)
    labels = attach_truth(telemetry, args.labels or out / "labels.csv")

    say(f"# Analysis of {node}\n")
    quality(telemetry, events)
    labelled, confusions, sweep = telemetry.iloc[0:0], {}, []
    if telemetry.truth.notna().any():
        labelled, confusions, sweep = labelled_sessions(telemetry, labels)
        train_days = [int(d) for d in args.train_days.split(",")]
        feature_fusion(telemetry, labels, train_days)
    use = usage(telemetry, events)
    figures(telemetry, labelled, confusions, sweep, use, out / "figures")

    summary = out / "summary.md"
    summary.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"\nWrote {summary} and figures in {out / 'figures'}")


if __name__ == "__main__":
    main()
