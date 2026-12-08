# SeatScout design document

This document explains how SeatScout works and why each design choice was made. The
[README](../README.md) gives the step-by-step set-up. All evaluation numbers come from the
labelled data and are recalculated by `server/analyse.py`, which writes them to `data/summary.md`.

**SeatScout in one paragraph.** A small radar under a library desk detects whether someone is
sitting there. A microcontroller turns the radar readings into one of three states: someone is
here (`PRESENT`), no one is here (`ABSENT`), or the system has no reliable data (`UNKNOWN`).
While the seat is empty, it also counts how long it has been empty. A small screen at the desk and
a web page on the student's phone show this, together with the desk's light level, temperature
and humidity. The student can then judge whether the seat is really free and whether it is
comfortable.

## 1. Problem and use case

A student walks into a busy library and looks for a desk. Many desks look free but are not: the
owner has gone for a short break, or has left a bag to hold the seat. Other desks are free but are
dark, warm or stuffy.

SeatScout helps with this in two ways:

- **How long the seat has been empty.** A desk that has been empty for 2 minutes is probably a
  short break. A desk that has been empty for 40 minutes probably is not.
- **What the desk is like.** Light level, temperature and humidity at the desk.

What SeatScout does **not** do: it cannot see bags or other belongings, and it does not know about
seat bookings. For this reason it never says a seat is "free". It only says that no person is
detected, and the display reminds the student to check for bags.

No camera is used and no personal data is collected.

## 2. System overview

The system has four parts that talk to each other over Wi-Fi using MQTT, a common lightweight
messaging protocol for IoT devices. In MQTT, devices send ("publish") messages to a central
program called a broker, and other programs receive ("subscribe to") them.

```
                         Wi-Fi / MQTT QoS 1
 Sensing node ─────────────────────────────► Mosquitto broker (local computer)
 ESP32-S3                                     │                     │
 ├ LD2410C (UART)   telemetry + events        │ telemetry + events  │ telemetry only
 ├ BH1750  (I2C)                              ▼                     ▼
 └ DHT11   (GPIO)
                                        Python recorder         Display node
                                        ├ check, remove copies  ESP32-C3 + SSD1306 OLED
                                        ├ SQLite database       └ shows NO DATA if
                                        ├ phone web page            reports stop
                                        └ analyse.py: CSV export, plots, summary
```

| Part | What it does |
|---|---|
| Sensing node (ESP32-S3 + 3 sensors) | Reads the sensors, decides PRESENT / ABSENT on the board itself, and sends the result |
| Mosquitto broker | Passes messages from the sensing node to everything that listens |
| Recorder (`server/recorder.py`) | Checks each message, removes duplicate copies, saves it in a SQLite database, and serves the phone web page |
| Display node (ESP32-C3 + OLED screen) | Shows the seat status at the desk |
| `server/analyse.py` | Exports the data to CSV, checks data quality, compares the system's output with the hand-written ground truth, and writes `data/summary.md` and the figures |

The sensing node sends two kinds of message:

- **Telemetry**, every 5 seconds: the current state plus all sensor readings.
- **Events**, only when the state changes (for example, from PRESENT to ABSENT).

## 3. Sensors

| Sensor | What it measures | How | How often |
|---|---|---|---|
| HLK-LD2410C | Whether a person is in front of it, how far away, and how strong the signal is | 24 GHz radar: it sends radio waves and measures the reflections. It detects both moving people and people sitting still (from breathing and small movements) | about 10 readings per second |
| BH1750 | Light level on the desk, in lux | Light sensor with a built-in converter | once every 5 s |
| DHT11 | Air temperature (°C) and relative humidity (%) | Simple digital climate sensor | once every 5 s (it cannot be read faster than once per second) |

Only the **radar** decides whether someone is at the seat. Light, temperature and humidity describe
how pleasant the desk is. They are shown to the student and analysed against occupancy, but they
do not change the PRESENT / ABSENT decision. Section 4 explains why light was tried in the decision
and then removed.

## 4. How the sensing node decides PRESENT or ABSENT

The radar reports a "target" about 10 times per second. Turning these raw reports into a reliable
seat state takes three steps.

**Step 1: only count people close to the seat (150 cm range).** The radar can see about 6 m. In the
first test, it kept following the user after they had stood up and walked away, out to 5.2 m, so
the seat was never shown as empty. The node now counts a report only if the person is within
150 cm of the radar, which covers the chair and nothing beyond it. The 150 cm value was chosen
from measurements; see [`calibration_protocol.md`](calibration_protocol.md). The raw distances are
still saved for analysis.

**Step 2: a vote every second.** Each second has about 10 radar reports. If more than half of them
show a target, that second counts as "someone there". This removes single wrong reports.

**Step 3: wait for the result to be stable before changing state.**

| Change | Rule |
|---|---|
| to PRESENT | 2 seconds in a row with someone there |
| to ABSENT | 20 seconds in a row with no one there |
| to UNKNOWN | no radar data at all for a whole 5 s report (the sensor has stopped working) |

The two waiting times are different on purpose:

- A new person is shown quickly (2 s), so two students are not sent to the same seat.
- An empty seat is shown only after 20 s, because a person sitting very still (reading, for
  example) can briefly disappear from the radar. Releasing the seat too early would tell other
  students that an occupied seat is empty.

**Why 20 seconds?** The labelled data was replayed with waiting times from 5 s to 40 s. Wrong
releases of a still reader drop sharply up to 20 s and only a little after that, while the delay
before an empty seat is shown keeps growing. Compared with 10 s, 20 s removed about two thirds of
the wrong releases on days not used to choose the value, at a cost of about half a percentage
point of overall accuracy. The cost is that a short false detection while the seat is empty is
also held for 20 s.

**The empty timer.** `absent_s` counts from the moment the person was last detected, not from when
the 20 s wait ended. So "empty for 3 minutes" really means 3 minutes.

**The 5-second report.** All radar readings in each 5 s period are averaged before sending, which
smooths out noise. The report includes `target_ratio`, the share of readings in which a person was
detected (0 = never, 1 = always). The light and climate sensors are read once per report. If a
read fails, the value is sent as empty (`null`).

### Things that were tried and not kept

**Using the light sensor to detect people or bags.** The idea was that a person or a bag would
shade the light sensor. Two positions were tested:

| Sensor position | What the data showed | Result |
|---|---|---|
| On top of the desk, facing up | Sitting down or leaving changed the light by only 2–6 %, much less than normal daylight changes | No useful information about presence |
| Under the desk | A first 5-minute test looked promising (empty 11.7 lx, seated 7.5–8.3 lx, bag 6.7 lx). Over the next 2 hours, the seated and empty ranges overlapped (seated 8–13 lx, empty 8–14 lx), because chair position and daylight mattered more | A rule that combined radar and light showed an empty seat as "bag left" for 1.8 hours. Only 8.6 % of its three-way decisions were correct, and only 5 % of its "bag" calls were right |

The light sensor was therefore moved back to the desk top, where it only reports desk brightness.
Detecting bags reliably would need a sensor that looks at the seat itself, such as a pressure mat
or an infrared distance sensor aimed at the chair.

**Combining several radar readings with a statistical model.** A logistic regression (a simple
statistical model) was trained to combine the target flag with the radar's signal strengths and
distance. It was trained on the first day and tested on the other days. It did not do better than
the radar's own target flag. The reason: when the radar misses a seated person, it reports nothing
near the seat at all, so no combination of readings from that moment can recover the person. The
firmware therefore keeps the simple target flag plus the waiting rules above.

## 5. Hardware and wiring

| Part | Approx. cost |
|---|---|
| ESP32-S3 DevKit (sensing node) | £10 |
| HLK-LD2410C radar | £4 |
| BH1750 light sensor | £3 |
| DHT11 temperature and humidity sensor | £2 |
| ESP32-C3 board with 0.96" SSD1306 OLED screen (display node) | £12 |
| **Total** | **≈ £31 (budget £50)** |

Sensing node (ESP32-S3):

| Sensor pin | ESP32-S3 pin |
|---|---|
| LD2410C VCC / GND | 5V / GND |
| LD2410C TX / RX | GPIO18 (board receives) / GPIO17 (board sends) |
| BH1750 VCC / GND | 3V3 / GND |
| BH1750 SDA / SCL / ADDR | GPIO8 / GPIO9 / GND (I2C address 0x23) |
| DHT11 VCC / GND / DATA | 3V3 / GND / GPIO4 (10 kΩ resistor from DATA to 3V3; already on module boards) |

Display node (ESP32-C3): SSD1306 SDA / SCL to GPIO6 / GPIO7, VCC to 3V3, I2C address 0x3C.

Wiring diagrams: [`images/wiring_sensing_node.png`](images/wiring_sensing_node.png) (breadboard)
and [`images/wiring.png`](images/wiring.png) (both nodes).

**Where each part goes:**

- **Radar:** under the desk, at the front edge, level, facing the chair. In the test set-up it was
  70 cm above the floor and 62 cm from the seated user's chest. Under the desk, laptops and books
  cannot block it.
- **Light sensor:** on the desk top, facing up.
- **Temperature and humidity sensor:** on the desk, away from the ESP32 and the radar, which get warm.
- **Screen:** at the end of the desk, where someone walking past can read it.

## 6. Message format

| Topic | Sent by | When | Received by |
|---|---|---|---|
| `siot/library/<seat>/telemetry` | sensing node | every 5 s | recorder, display node |
| `siot/library/<seat>/event` | sensing node | when the state changes | recorder |

Both use MQTT QoS 1: the broker keeps resending a message until it is acknowledged. A message can
therefore arrive twice but is not silently lost while the connection is up.

Example telemetry message:

```json
{"node":"seat01","boot":3141592653,"seq":120,"uptime_s":600,"presence":"ABSENT","absent_s":95,
 "frames":50,"target_ratio":0.0,"mov_cm":0.0,"mov_e":0.0,"sta_cm":0.0,"sta_e":0.0,"det_cm":0.0,
 "lux":312.5,"temp_c":22.0,"rh_pct":45.0}
```

| Field | Meaning |
|---|---|
| `node` | seat name |
| `boot` | random number chosen each time the node is switched on |
| `seq` | message counter, counts up by one per message (telemetry and events share it) |
| `uptime_s` | seconds since the node was switched on |
| `presence` | `PRESENT`, `ABSENT` or `UNKNOWN` |
| `absent_s` | seconds the seat has been empty (0 while PRESENT) |
| `frames` | number of radar readings in this 5 s report (≈ 50) |
| `target_ratio` | share of those readings with a person inside the seat range |
| `mov_cm`, `mov_e` | average distance and signal strength of a moving target |
| `sta_cm`, `sta_e` | average distance and signal strength of a still target |
| `det_cm` | average detection distance |
| `lux`, `temp_c`, `rh_pct` | light, temperature, humidity |

An event message has only the first six fields.

Two design points:

- **Finding duplicates and lost messages.** `boot` + `seq` gives every message a unique ID. If the
  same ID arrives twice, the recorder keeps one copy. If a number is skipped, a message was lost,
  and the analysis counts these gaps.
- **No calendar dates.** The node only knows how long it has been on. When a message arrives, the
  recorder adds `day` (0 for the first day of collection, then 1, 2, …) and `tod_s` (time of day
  in seconds). This is enough to study daily patterns without storing dates.

## 7. Recorder, database and phone page

**Checking messages.** A message is rejected (and counted) if it is not valid JSON, if a required
field is missing, or if a field has the wrong type. Sensor values outside what the sensor can
physically measure are saved as empty (`NULL`): light outside 0–54 613 lx, temperature outside
0–50 °C, humidity outside 20–90 %.

**Removing duplicates.** The database only accepts one row per (`node`, `boot`, `seq`).

**Storage.** A SQLite database file, `data/readings.db`, with one table for telemetry and one for
events.

**Web server** (port 8000, same Wi-Fi network):

| Address | What it returns |
|---|---|
| `/` | the phone web page (`server/web/index.html`) |
| `/api/seats` | current state of every seat (JSON) |
| `/api/history?node=<seat>` | how often the seat was in use: per hour today, per hour over all days, per minute over the last 2 h |
| `/api/telemetry.csv`, `/api/events.csv` | all stored data as CSV |

If a seat has sent nothing for 15 s, it is shown as `UNKNOWN`, the same as on the desk screen.

**The phone page.** One web page with no external libraries, updated every 5 seconds.

- **Room map.** The main screen shows the reading room like an airline seat map: 4 rows of 4 seats
  (A B | aisle | C D), with windows along column A, bookshelves at the front and the entrance at the
  back. Above the map are counts of seats with no one, recently left, and in use.
- **Map modes.** A switch changes the map between seat status and the light, temperature or
  humidity at each seat, so the student can compare the whole room at a glance.
- **Best seats now.** Below the map, the three best seats: empty first, then good light and
  temperature.
- **Seat details.** Tapping a seat shows its status with a running empty timer, the light,
  temperature and humidity in plain words, the last 2 hours as a strip, and a by-hour chart (today
  compared with a usual day) with the quietest coming hour. Students can star favourite seats. For
  the real seat, the page also has the buttons used to record ground truth during testing.

The phone page and the desk screen use the same wording:

| System state | Shown as |
|---|---|
| `PRESENT` | *In use* |
| `ABSENT`, under 10 min | *Recently left* (may be a short break) |
| `ABSENT`, 10 min or more | *No one here* |
| `UNKNOWN` | *No data* |

The labels for light (Dim below 50 lx, Soft 50–150 lx, Bright above 150 lx), temperature (Cool
below 19 °C, Warm above 24 °C) and humidity (Dry below 30 %, Humid above 60 %) are for display
only. They do not affect the presence decision.

**Simulated seats (for the demonstration only).** Only one real seat, seat01, has hardware. It is
at position 2B on the map, the position of the test desk: next to the aisle, with seat 3B, which is
usually taken, behind it. Both are outside the 150 cm range. So that the map shows a whole room,
the recorder adds 15 simulated seats (seat02–seat16) from `server/demo_seats.py`. They follow a
fixed pattern: people sit for 25–150 minutes with short breaks, it is busier around midday, light
falls with distance from the window, and it is cooler near the entrance. All values stay within the
ranges measured at seat01. Simulated seats:

- are marked as simulated in the app and in the API (`"simulated": true`),
- are never saved in the database and are never used in the analysis,
- can be switched off with `python recorder.py --no-demo`.

## 8. Desk screen (display node)

The 128 × 64 pixel screen (layout in `firmware/display_node/oled_ui.h`) shows:

- a top line with the seat name, a dot that flashes each time a report arrives, and a connection icon,
- a large icon and the status in large text,
- two short lines of explanation,
- a bottom line with light, temperature and humidity.

| System state | Screen shows | Explanation lines |
|---|---|---|
| `ABSENT`, 10 min or more | NO ONE (check mark) | for 34 min / check for bags |
| `ABSENT`, under 10 min | LEFT (clock) | 2:35 ago / may come back |
| `PRESENT` | IN USE (person) | someone is here |
| `UNKNOWN`, or no report for 15 s | NO DATA (?) | the reason: no Wi-Fi / no broker / sensor silent |

Details:

- The empty timer counts up every second on the screen itself, even though reports arrive every 5 s.
- When the state changes, the new status slides in, so a passer-by notices it.
- If the screen loses its connection, or the latest report is more than 15 s old (three missed
  reports), it shows NO DATA. It never shows an old "no one" that may no longer be true.
- Pictures of the four screens, drawn from the real screen code:
  [`images/oled_screens.png`](images/oled_screens.png).

**Staying connected.** Two Wi-Fi problems were found and fixed:

1. After a Wi-Fi drop, the board did not always reconnect by itself to the login-based (802.1x)
   network. The firmware now repeats the full connection every 15 s while Wi-Fi is down.
2. Inside its case, the small ESP32-C3 board could not connect at all, because its tiny antenna was
   too weak there. Lowering the transmit power, a common fix for these boards, solved it. The
   wires are also kept away from the antenna end.

## 9. Testing before the hardware was ready (emulation)

`server/emulate_node.py` is a software copy of the sensing node. It sends the same messages, uses
the same decision logic, and follows a scripted story: empty → seated → short break → seated →
bag left → seated → empty. It adds simple sensor errors: the radar misses 5 % of readings, gives a
false target in 2 % of readings, and 1 % of messages are lost. The true state at every moment is
saved in `data/emulated/labels.csv`. This let the whole system (broker, recorder, phone page,
screen, analysis) be built and tested before real data existed.

Result of one 1000-second run:

| Decision logic | Correct (5 s samples) | Changes missed | Delay to PRESENT / ABSENT |
|---|---|---|---|
| First version: release only after a period with no target reading at all | 79 % | 1 of 6 (a 20 s break) | 2 s / 54–254 s |
| Final version: 1 s vote + waiting rules | 93 % | 0 of 6 | 3 s / 11–12 s |
| Simple baseline: majority of the 5 s report, no waiting | 97 % | 0 of 6 | ≤ 5 s |

What this shows:

- The first version failed because a single false reading reset its timer. This is why the 1 s
  vote was added.
- The remaining errors of the final version come from the intended waiting time.
- The simple baseline scores highest here only because the emulator's errors are random and short.
  The emulator does not model a still person disappearing from the radar for many seconds, which is
  exactly what the waiting rule is for. On the real labelled data, such gaps did occur, and the
  final version made clearly fewer wrong releases than the baseline (see `data/summary.md`).

The emulation also suggested that light plus radar could tell a person from a bag. This was the
reason for the light test in section 4. The real data did not confirm it, so light was removed
from the decision. The emulator still uses its original 10 s release time.

## 10. Testing with the real hardware

Checks used during development:

1. **Serial monitor** (USB): a report every 5 s with about 50 radar readings, and a line for each
   state change.
2. **MQTT monitor:** `mosquitto_sub -t "siot/library/#" -v` shows both message types.
3. **Recorder and analysis:** the recorder prints each stored row; `analyse.py` reports lost
   messages and invalid sensor values.
4. **Desk test with ground truth.** A person follows the same story as the emulation (empty → sit →
   short break → sit → leave a bag → return → leave). At each change, they press a button on the
   phone page: PRESENT, ABSENT, OBJECT (only a bag on the seat), BEHIND (seat empty, someone sitting
   behind) or END. The buttons write `data/labels.csv`. `analyse.py` then compares the system's
   output with these labels and reports accuracy, errors and delays, in the same form as section 9.
5. **Power cut:** unplugging the sensing node makes the screen and phone page show NO DATA within 15 s.
6. **Seat range:** see [`calibration_protocol.md`](calibration_protocol.md).

Timed tests (each repeated 3 times with a stopwatch; the mean is shown):

| Test | Result | Target |
|---|---|---|
| Unplug the sensing node → screen and phone show NO DATA | 14.9 s (14.3–15.4 s) | within 15 s of the last report |
| Plug it back in → correct state on the screen | 10.0 s (9.6–10.5 s) | correct state after restart |
| Stand up and leave → screen shows LEFT | 22.5 s | 20 s wait + message delivery |
| Sit down → screen shows IN USE | 5.3 s | 2 s wait + message delivery |
| Stop the broker, user leaves, restart the broker after 100 s | screen shows LEFT, 1:49 away, within 5 s | node keeps the state and the timer |

What the broker test showed:

- The 28 reports sent while the broker was off were lost. This is by design: the node does not
  store old reports. The loss appears in the data as one gap in the message counter.
- The recorder took about 45 s too long to reconnect, because its MQTT library waits longer after
  each failed attempt. This wait is now capped at 5 s.
- The two reports a node makes right after power-on, before it has joined Wi-Fi, are also lost and
  show as a small gap.

## 11. Data volume, scaling and power

**Data volume (estimate, then checked against the real database):**

| Item | One seat | 100 seats |
|---|---|---|
| Telemetry message size (measured at the broker) | 232 bytes every 5 s (~46 B/s) | ~4.6 kB/s |
| Database rows per week | ~121 000 | ~12 million |
| Database size per week | ~22 MB | ~2.2 GB |

Real database: about 60 000 telemetry rows in 9.5 MB (about 156 bytes per row). This equals about
19 MB per week for one seat, close to the estimate.

One broker and one SQLite file can handle this. For a whole building, the recorder would move to a
database designed for time-series data. The 5 s report period could also be made longer, because
state changes are still sent immediately as events.

**Processing load:**

- **Sensing node:** a fixed, small amount of work per radar reading, and fixed-size memory buffers.
  Memory use does not grow the longer it runs. Measured from the Arduino compile output: the
  firmware uses 1 095 316 bytes of flash (83 % of the space available) and 50 144 bytes of RAM
  (15 %), leaving 277 536 bytes free while running. Most of this is the Wi-Fi software.
- **Recorder:** one quick database lookup per message to reject duplicates.
- **Analysis:** reads each 5 s record once; the waiting-time comparison replays the data once per
  setting.
- **More seats:** the load grows in direct proportion to the number of seats.

**Power (from the datasheets; no power meter was available, so this was not measured):**

| Part | Current | Source |
|---|---|---|
| LD2410C radar | 79 mA average at 5 V | Hi-Link manual |
| ESP32-S3 | ~70–100 mA average at 3.3 V (receiving 88 mA, short sending peaks 283–340 mA, light sleep 51–66 mA) | ESP32-S3 datasheet §5.6 |
| BH1750 + DHT11 | under 1 mA | datasheets |
| **Whole sensing node from 5 V USB** | **~150–180 mA ≈ 0.75–0.9 W ≈ 18–22 Wh per day** | |

A 10 Ah power bank (about 37 Wh) would last less than two days. The design therefore assumes desks
with a power socket. The radar uses the most power.

## 12. Security and privacy

- No images, sound or personal IDs are collected. Only radar distance and signal strength, desk
  light level, and room temperature and humidity.
- Wi-Fi and broker settings, including passwords, are in `config.h`, which is not uploaded to git.
- In this prototype, anyone on the local network can connect to the broker. A real deployment
  would add MQTT usernames and passwords, per-topic access rules, encryption (TLS, port 8883), and
  HTTPS for the web page.

## 13. Design changes made because of test results

| Change | Test result that caused it |
|---|---|
| Added the 1 s vote before the waiting rules | Emulation: single false readings kept resetting the empty timer |
| Added the 150 cm seat range | First desk test: the radar followed the user out to 5.2 m, so the seat was never shown as empty |
| Removed light from the presence decision | Light under the desk depended on chair position and daylight; an empty seat was shown as "bag left" for 1.8 h |
| Changed the release wait from 10 s to 20 s | Comparison of waiting times on labelled data, checked on days not used to choose it |
| Display node reconnects every 15 s and uses lower transmit power | Screen stayed on *no Wi-Fi* after a drop, and could not connect inside its case |
| Recorder reconnect wait capped at 5 s | Broker test: the recorder reconnected 45 s late |
