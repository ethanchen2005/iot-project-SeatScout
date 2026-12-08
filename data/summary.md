# Analysis of seat01

## 1. Data quality

- Telemetry windows: 63121 (87.7 h), events: 467, node restarts: 22
- Delivered 63588 of 63893 messages (99.52 %), lost 305 (sequence gaps)
- Windows without radar reports: 0
- Invalid BH1750 illuminance: 0 (0.0 %)
- Invalid DHT11 temperature: 141 (0.2 %)
- Invalid DHT11 humidity: 141 (0.2 %)
- Days covered: 6
- Time share of estimated states: ABSENT 52.8%, PRESENT 45.0%, OBJECT 2.2%

## 2. Labelled sessions

- Labelled windows: 21086 (ABSENT 11455, PRESENT 9470, OBJECT 90, BEHIND 71)

### Feature distributions and separability (seated vs. not seated)

| Feature | median PRESENT | median ABSENT | median OBJECT | median BEHIND | KS D | p |
|---|---|---|---|---|---|---|
| target_ratio | 0.98 | 0.00 | 0.00 | 0.00 | 0.91 | 0.0e+00 |
| sta_e | 100.00 | 12.50 | 51.20 | 100.00 | 0.90 | 0.0e+00 |
| mov_e | 76.70 | 0.00 | 0.00 | 53.00 | 0.88 | 0.0e+00 |
| near_cm | 83.60 | 285.00 | 248.75 | 210.10 | 0.64 | 0.0e+00 |
| lux_rel | 0.91 | 1.00 | 1.24 | 1.00 | 0.48 | 0.0e+00 |
| temp_c | 23.20 | 22.80 | 20.30 | 21.50 | 0.21 | 1.9e-197 |
| rh_pct | 57.00 | 56.00 | 61.00 | 54.00 | 0.26 | 1.3e-319 |

KS D near 1: the feature separates seated from not seated well; near 0: it does not.

### Seat-range calibration

- Seated: 95th percentile of nearest distance 199 cm; person behind: 5th percentile 152 cm; the distributions overlap, so distance alone cannot separate them; change the mounting angle (current 150 cm)

### Per labelled interval

| Start (time of day) | Truth | Duration | Nearest target cm: median (5th-95th pct) | Shown PRESENT |
|---|---|---|---|---|
| 13:29 | PRESENT | 3.6 min | 67 (47-100) | 100% |
| 13:33 | ABSENT | 6.2 min | 374 (374-376) | 3% |
| 13:39 | PRESENT | 4.8 min | 75 (66-97) | 100% |
| 13:44 | ABSENT | 89.2 min | 380 (30-489) | 1% |
| 15:13 | PRESENT | 105.3 min | 76 (59-123) | 99% |
| 17:00 | ABSENT | 34.7 min | 392 (392-392) | 0% |
| 17:35 | PRESENT | 39.8 min | 77 (68-101) | 100% |
| 18:16 | ABSENT | 5.2 min | 418 (418-418) | 0% |
| 18:22 | ABSENT | 15.5 min | 358 (345-389) | 1% |
| 18:37 | PRESENT | 6.9 min | 90 (71-227) | 94% |
| 18:44 | ABSENT | 87.2 min | 30 (30-380) | 14% |
| 20:12 | PRESENT | 214.7 min | 76 (30-160) | 100% |
| 10:49 | PRESENT | 5.9 min | 80 (72-341) | 94% |
| 10:55 | ABSENT | 0.1 min | 390 (390-390) | 0% |
| 10:55 | PRESENT | 0.1 min | 319 (319-319) | 100% |
| 10:55 | BEHIND | 1.0 min | 313 (205-331) | 0% |
| 10:57 | ABSENT | 3.6 min | 362 (271-362) | 0% |
| 11:00 | PRESENT | 106.8 min | 86 (62-521) | 86% |
| 12:47 | ABSENT | 113.1 min | 448 (99-503) | 12% |
| 14:40 | PRESENT | 158.0 min | 87 (70-148) | 97% |
| 17:19 | ABSENT | 380.4 min | 232 (30-525) | 3% |
| 11:29 | ABSENT | 1.4 min | 246 (30-373) | 35% |
| 11:31 | PRESENT | 1.8 min | 64 (30-88) | 100% |
| 11:33 | PRESENT | 2.0 min | 98 (72-128) | 100% |
| 11:35 | OBJECT | 1.6 min | 242 (236-252) | 5% |
| 11:36 | PRESENT | 0.4 min | 60 (52-123) | 100% |
| 11:57 | ABSENT | 2.7 min | 309 (207-319) | 38% |
| 12:00 | OBJECT | 4.8 min | 285 (208-318) | 0% |
| 12:05 | ABSENT | 108.9 min | 246 (30-368) | 3% |
| 21:39 | PRESENT | 80.5 min | 98 (73-299) | 85% |
| 23:01 | ABSENT | 24.0 min | 413 (206-500) | 3% |
| 23:25 | ABSENT | 5.1 min | 413 (413-413) | 0% |
| 12:35 | PRESENT | 4.7 min | 194 (86-459) | 48% |
| 12:39 | ABSENT | 76.3 min | 222 (216-444) | 1% |
| 13:56 | PRESENT | 47.2 min | 103 (56-144) | 100% |
| 14:44 | ABSENT | 1.0 min | 232 (219-237) | 25% |
| 14:45 | PRESENT | 1.2 min | 62 (51-83) | 100% |
| 14:46 | PRESENT | 1.1 min | 44 (37-59) | 100% |
| 14:47 | PRESENT | 1.2 min | 142 (69-195) | 100% |
| 14:48 | BEHIND | 1.3 min | 237 (151-257) | 56% |
| 14:50 | BEHIND | 1.3 min | 193 (77-294) | 38% |
| 14:51 | OBJECT | 1.1 min | 457 (235-457) | 38% |
| 15:02 | BEHIND | 2.2 min | 203 (179-219) | 26% |
| 15:05 | PRESENT | 3.3 min | 52 (41-64) | 100% |

### Methods compared (window-level replays on the same data)

| Method | Accuracy (seated / not) | PRESENT P / R | ABSENT P / R | False releases | State changes | 3-state accuracy | OBJECT P / R |
|---|---|---|---|---|---|---|---|
| Baseline: target ratio > 0.5 | 95.5% | 0.96 / 0.94 | 0.95 / 0.97 | 92 | 340 (true 30) | 95.0% | 0.00 / 0.00 |
| Radar, 10 s confirmation | 95.6% | 0.95 / 0.95 | 0.96 / 0.96 | 46 | 248 (true 30) | 95.1% | 0.00 / 0.00 |
| Radar, 20 s confirmation (final) | 95.2% | 0.94 / 0.96 | 0.96 / 0.95 | 18 | 176 (true 30) | 94.8% | 0.00 / 0.00 |
| Radar + light rule (withdrawn) | 93.6% | 0.90 / 0.97 | 0.97 / 0.91 | 7 | 128 (true 30) | 48.8% | 0.01 / 0.76 |

False release: the seat stops showing PRESENT while the person is still seated.

### Transition latency (5 s window resolution)

- PRESENT->ABSENT at 4306 s: Baseline 7 s, Radar, 10 s confirmation 12 s, Radar, 20 s confirmation (final) 22 s, Radar + light rule (withdrawn) 62 s
- ABSENT->PRESENT at 4683 s: Baseline 5 s, Radar, 10 s confirmation 5 s, Radar, 20 s confirmation (final) 5 s, Radar + light rule (withdrawn) 5 s
- PRESENT->ABSENT at 4976 s: Baseline 6 s, Radar, 10 s confirmation 12 s, Radar, 20 s confirmation (final) 22 s, Radar + light rule (withdrawn) 62 s
- ABSENT->PRESENT at 10335 s: Baseline 3 s, Radar, 10 s confirmation 3 s, Radar, 20 s confirmation (final) 3 s, Radar + light rule (withdrawn) 3 s
- ABSENT->PRESENT at 22594 s: Baseline 10 s, Radar, 10 s confirmation 10 s, Radar, 20 s confirmation (final) 10 s, Radar + light rule (withdrawn) 10 s
- PRESENT->ABSENT at 23014 s: Baseline 0 s, Radar, 10 s confirmation 0 s, Radar, 20 s confirmation (final) 0 s, Radar + light rule (withdrawn) 25 s
- ABSENT->PRESENT at 28256 s: Baseline 3 s, Radar, 10 s confirmation 3 s, Radar, 20 s confirmation (final) 3 s, Radar + light rule (withdrawn) 3 s
- PRESENT->ABSENT at 398 s: Baseline 0 s, Radar, 10 s confirmation 0 s, Radar, 20 s confirmation (final) 0 s, Radar + light rule (withdrawn) missed
- PRESENT->ABSENT at 422 s: Baseline 1 s, Radar, 10 s confirmation 1 s, Radar, 20 s confirmation (final) 11 s, Radar + light rule (withdrawn) 51 s
- ABSENT->PRESENT at 704 s: Baseline 9 s, Radar, 10 s confirmation 9 s, Radar, 20 s confirmation (final) 9 s, Radar + light rule (withdrawn) 9 s
- PRESENT->ABSENT at 7114 s: Baseline 4 s, Radar, 10 s confirmation 4 s, Radar, 20 s confirmation (final) 4 s, Radar + light rule (withdrawn) 4 s
- ABSENT->PRESENT at 13911 s: Baseline 7 s, Radar, 10 s confirmation 7 s, Radar, 20 s confirmation (final) 7 s, Radar + light rule (withdrawn) 7 s
- PRESENT->ABSENT at 23410 s: Baseline 8 s, Radar, 10 s confirmation 12 s, Radar, 20 s confirmation (final) 22 s, Radar + light rule (withdrawn) 62 s
- ABSENT->PRESENT at 2904 s: Baseline 2 s, Radar, 10 s confirmation 2 s, Radar, 20 s confirmation (final) 2 s, Radar + light rule (withdrawn) 2 s
- PRESENT->ABSENT at 3136 s: Baseline 5 s, Radar, 10 s confirmation 10 s, Radar, 20 s confirmation (final) 20 s, Radar + light rule (withdrawn) 60 s
- ABSENT->PRESENT at 3238 s: Baseline 8 s, Radar, 10 s confirmation 8 s, Radar, 20 s confirmation (final) 8 s, Radar + light rule (withdrawn) 8 s
- PRESENT->ABSENT at 4982 s: Baseline 8 s, Radar, 10 s confirmation 13 s, Radar, 20 s confirmation (final) 23 s, Radar + light rule (withdrawn) 63 s
- ABSENT->PRESENT at 9566 s: Baseline 4 s, Radar, 10 s confirmation 4 s, Radar, 20 s confirmation (final) 4 s, Radar + light rule (withdrawn) 4 s
- PRESENT->ABSENT at 12448 s: Baseline 9 s, Radar, 10 s confirmation 14 s, Radar, 20 s confirmation (final) 24 s, Radar + light rule (withdrawn) 64 s
- ABSENT->PRESENT at 12515 s: Baseline 7 s, Radar, 10 s confirmation 7 s, Radar, 20 s confirmation (final) 7 s, Radar + light rule (withdrawn) 7 s
- PRESENT->ABSENT at 12736 s: Baseline 6 s, Radar, 10 s confirmation 11 s, Radar, 20 s confirmation (final) 21 s, Radar + light rule (withdrawn) 61 s

### ABSENT confirmation sweep (window-level replay)

| Confirmation | Accuracy | False releases | Mean release delay |
|---|---|---|---|
| 5 s | 95.5% | 92 | 5 s |
| 10 s | 95.6% | 46 | 8 s |
| 15 s | 95.4% | 28 | 12 s |
| 20 s | 95.2% | 18 | 15 s |
| 25 s | 95.0% | 17 | 19 s |
| 30 s | 94.8% | 14 | 23 s |
| 35 s | 94.5% | 10 | 26 s |
| 40 s | 94.3% | 9 | 31 s |
| 45 s | 94.0% | 9 | 38 s |
| 50 s | 93.8% | 7 | 42 s |
| 55 s | 93.6% | 7 | 47 s |
| 60 s | 93.3% | 7 | 51 s |

## 2b. Radar feature fusion (logistic regression)

- Trained on day(s) 0 (7357 windows), tested on the other labelled days (13729 windows). Features are standardised with the training mean and SD; each window's probability then passes through the same confirmation replay as the firmware.

| Features | Confirmation | Accuracy | PRESENT P / R | ABSENT P / R | False releases | Mean release delay |
|---|---|---|---|---|---|---|
| Target flag only | 10 s | 94.4% | 0.93 / 0.91 | 0.95 / 0.96 | 26 | 8.2 s |
| Target flag only | 20 s | 94.1% | 0.92 / 0.92 | 0.95 / 0.95 | 14 | 15.7 s |
| Flag + energies + distance | 10 s | 93.1% | 0.88 / 0.93 | 0.96 / 0.93 | 14 | 19.2 s |
| Flag + energies + distance | 20 s | 92.5% | 0.87 / 0.93 | 0.96 / 0.92 | 9 | 17.2 s |
| Flag + seat-zone energies | 10 s | 94.4% | 0.94 / 0.91 | 0.95 / 0.97 | 33 | 8.2 s |
| Flag + seat-zone energies | 20 s | 94.2% | 0.92 / 0.92 | 0.95 / 0.96 | 16 | 14.4 s |

Standardised weights (a larger magnitude means a larger influence on the decision):

- Target flag only: bias +1.04, target_ratio +3.89
- Flag + energies + distance: bias +0.37, target_ratio +1.00, sta_e +3.46, mov_e +1.79, near_cm -0.30
- Flag + seat-zone energies: bias +1.89, target_ratio +3.29, sta_e_seat -0.91, mov_e_seat +2.35

## 3. Usage patterns

- Absence episodes: 233, median 1.3 min; 73% shorter than 5 min, 84% shorter than 15 min, 91% shorter than 30 min
- Most occupied hour: 15:00 (90% of windows PRESENT)
- Presence vs. detrended humidity: strongest r = +0.11 at 60 min lag
- Presence vs. detrended temperature: strongest r = +0.09 at 10 min lag

