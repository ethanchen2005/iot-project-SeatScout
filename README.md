# SeatScout

### Finding a Truly Free and Comfortable Library Seat

**DESE71003 Sensing & Internet of Things – coursework project**

## Project Description

SeatScout tells a student, before they walk over, whether a library seat has a person at it, how long
that person has been away, and how bright, warm and humid the desk is. A radar under the desk detects
the person (no camera, no microphone), the microcontroller decides the seat state, and the result is
shown on a phone page and on a small screen at the desk.

**Key Technical Features:**

  * **Sensing node (ESP32-S3):** 24 GHz mmWave radar (LD2410C) for presence, BH1750 for desk light,
    DHT11 for temperature and humidity.
  * **On-device decision:** only targets within **150 cm** count as "at this seat"; a 1 s majority vote,
    then **2 s** to show *in use* and **20 s** to show *left*, plus a timer of how long the seat has been empty.
  * **Messaging and storage:** MQTT (QoS 1) to a local Mosquitto broker; a Python recorder checks each
    message, removes duplicates and stores it in SQLite.
  * **Outputs:** a desk display (ESP32-C3 + OLED) and a phone page with a seat map of the reading room.
  * **Evaluation:** `analyse.py` scores the system against hand-recorded ground truth.

<table>
  <tr>
    <td align="center"><img src="docs/images/oled_photo.jpg" alt="OLED display at the desk showing IN USE" width="420"></td>
    <td align="center"><img src="docs/images/app_room.png" alt="Phone page with the reading-room seat map" width="200"></td>
  </tr>
  <tr>
    <td align="center"><em>Desk display (ESP32-C3 + OLED)</em></td>
    <td align="center"><em>Phone page: seat map of the reading room</em></td>
  </tr>
</table>

| Screen | Meaning |
|---|---|
| **IN USE** | someone is sitting at the seat |
| **LEFT · 4:12 ago** | the person left less than 10 min ago and may come back |
| **NO ONE** | nobody has been at the seat for 10 min or more |
| **NO DATA** | no report for 15 s, so the state is unknown |

> Belongings are **not** detected: a bag on an empty chair still shows *LEFT* or *NO ONE*.

<p align="center">
  <img src="docs/images/oled_screens.png" alt="The four OLED screens: IN USE, LEFT, NO ONE, NO DATA" width="640">
</p>

Only **seat01** has hardware. So that the map shows a whole room, the recorder adds 15 **simulated**
seats (marked *simulated*, never stored, never analysed). More detail: [`docs/design.md`](docs/design.md).

```mermaid
flowchart LR
    R[LD2410C radar] --> S[ESP32-S3<br/>seat state + timer]
    L[BH1750 light] --> S
    T[DHT11 temp/humidity] --> S
    S -- "MQTT, every 5 s + on change" --> B[Mosquitto broker]
    B --> REC[recorder.py] --> DB[(SQLite)]
    REC --> P[Phone page, port 8000]
    DB --> AN[analyse.py]
    B --> D[Display node<br/>ESP32-C3 + OLED]
```

-----

## Repository Layout

```text
SeatScout/
├── CAD/                          # 3D-printed enclosures
│   ├── ESP32 S3 case.stl         # sensing node board
│   ├── ld2410c case.gcode.3mf    # radar
│   └── OLED case.gcode.3mf       # display node
├── firmware/
│   ├── seat_node/                # sensing node (ESP32-S3)
│   │   ├── seat_node.ino
│   │   └── config.example.h      # copy to config.h and fill in
│   └── display_node/             # desk display (ESP32-C3)
│       ├── display_node.ino
│       ├── oled_ui.h             # screen layouts
│       └── config.example.h      # copy to config.h and fill in
├── server/
│   ├── recorder.py               # MQTT -> checks -> SQLite, phone page and API
│   ├── web/index.html            # phone page
│   ├── demo_seats.py             # simulated seats for the room map
│   ├── analyse.py                # all evaluation numbers and figures
│   ├── report_figures.py         # redraws the report's data figures
│   ├── emulate_node.py           # software sensing node (no hardware needed)
│   ├── mosquitto.conf            # broker settings
│   ├── requirements.txt          # Python packages
│   └── start_windows.bat         # starts broker + recorder on Windows
├── data/
│   ├── readings.db               # the recorded deployment (SQLite)
│   ├── summary.md                # all evaluation numbers (output of analyse.py)
│   ├── labels.csv                # ground-truth intervals
│   └── labels_raw.csv            # original versions of the corrected labels
├── docs/
│   ├── design.md                 # design document
│   ├── calibration_protocol.md   # how the 150 cm seat range was chosen
│   └── images/
└── README.md
```

The coursework report is submitted separately as a PDF.

-----

## Hardware

### Parts

| Part | Used for |
|---|---|
| ESP32-S3 development board | sensing node |
| HLK-LD2410C 24 GHz mmWave radar | detecting the person |
| BH1750 light sensor module | desk light level |
| DHT11 temperature/humidity module | desk temperature and humidity |
| ESP32-C3 board (e.g. "Super Mini") + SSD1306 0.96" OLED (I²C) | desk display |
| Breadboard, jumper wires, 2 × USB 5 V supply | wiring and power |
| A computer (Windows, macOS or Linux) | broker, recorder, analysis |

Both nodes, the computer and the phone must be on the **same Wi-Fi network**.

### Wiring

All signal pins are 3.3 V; only the radar is **powered** from 5 V. Connect every GND to GND.

<p align="center">
  <img src="docs/images/wiring_sensing_node.png" alt="Breadboard wiring of the sensing node" width="640">
</p>

| Module | Pin | ESP32-S3 | Note |
|---|---|---|---|
| LD2410C | VCC / GND | **5V** / GND | |
| | TX / RX | **GPIO18** / **GPIO17** | UART, 256000 baud |
| BH1750 | VCC / GND | **3V3** / GND | |
| | SDA / SCL / ADDR | **GPIO8** / **GPIO9** / GND | I²C address 0x23 |
| DHT11 | VCC / GND / DATA | **3V3** / GND / **GPIO4** | bare sensor: 10 kΩ from DATA to 3V3 |

| Module | Pin | ESP32-C3 | Note |
|---|---|---|---|
| SSD1306 OLED | VCC / GND | **3V3** / GND | |
| | SDA / SCL | **GPIO6** / **GPIO7** | I²C address 0x3C |

The two nodes are not wired to each other; they talk over Wi-Fi.

<p align="center">
  <img src="docs/images/wiring.png" alt="Schematic of the sensing node and the display node" width="760">
</p>

### Enclosures and placement

The `CAD/` folder holds the printable cases: `ESP32 S3 case.stl` is the 3D model, the two `.gcode.3mf`
files are sliced print projects (open them in a slicer such as Bambu Studio or OrcaSlicer, or re-slice for
your printer).

- **Radar:** under the tabletop at the front edge, level, facing the chair; the seated person's chest is
  about 60 cm away. Under the desk, laptops and books cannot block it.
- **BH1750:** on the desk top, facing up. **DHT11:** at desk height, away from laptops and direct sun.
- **Display node:** where passers-by can see it. Keep wires away from the ESP32-C3 antenna (the end
  without the USB socket).

-----

## Prerequisites & Installation

### 1\. Python packages

Install **Python 3.10+**, then from the repository folder:

```bash
pip install -r server/requirements.txt
```

### 2\. Mosquitto broker

Install [Mosquitto](https://mosquitto.org/download/) with the default options.

> **Windows:** the installer starts a background service that only accepts local connections, so the
> ESP32 cannot reach it. In a terminal **run as administrator**, stop it and open the two ports:
>
> ```bat
> net stop mosquitto
> sc config mosquitto start= demand
> netsh advfirewall firewall add rule name="SeatScout MQTT" dir=in action=allow protocol=TCP localport=1883
> netsh advfirewall firewall add rule name="SeatScout web" dir=in action=allow protocol=TCP localport=8000
> ```

### 3\. Arduino IDE

In [Arduino IDE 2](https://www.arduino.cc/en/software):

  * *Boards Manager:* install **esp32 by Espressif Systems**.
  * *Library Manager:* install **MQTT** (Joel Gaehwiler), **DHT sensor library** (Adafruit),
    **Adafruit SSD1306** and **Adafruit GFX Library**. The BH1750 needs no library.

-----

## Configuration

In **both** `firmware/seat_node/` and `firmware/display_node/`, copy `config.example.h` to `config.h`
and fill it in. `config.h` is in `.gitignore`, so passwords are never uploaded.

| Setting | Example | Description |
| :--- | :--- | :--- |
| `WIFI_SSID` / `WIFI_PASS` | `"my-wifi"` | Wi-Fi name and password. |
| `WIFI_EAP_USER` / `WIFI_EAP_PASS` | – | Only for login-based (802.1x) networks; uncomment to use instead of `WIFI_PASS`. |
| `MQTT_HOST` | `"192.168.1.10"` | IP of the computer running Mosquitto (`ipconfig` on Windows, `ipconfig getifaddr en0` on macOS, `hostname -I` on Linux). |
| `MQTT_PORT` | `1883` | Broker port. |
| `NODE_ID` | `"seat01"` | Seat name, sensing node only. |
| `SEAT_ID` | `"seat01"` | Display node only; must match `NODE_ID`. |

-----

## Usage Guide

### Step 1: Upload the firmware

| | Sensing node | Display node |
|---|---|---|
| Sketch | `firmware/seat_node/seat_node.ino` | `firmware/display_node/display_node.ino` |
| *Tools → Board* | ESP32S3 Dev Module | ESP32C3 Dev Module |
| *Tools → USB CDC On Boot* | Enabled | Enabled |

If the upload does not start, hold **BOOT**, press **RST**, release **BOOT** and try again. The Serial
Monitor (115200 baud) of a working sensing node shows:

```text
seat_node: seat range 150 cm, vote 1000 ms, PRESENT 2000 ms, ABSENT 20000 ms, telemetry 5000 ms
WiFi connected, IP 192.168.1.23
MQTT connected
{"node":"seat01","boot":...,"seq":2,"presence":"PRESENT",...}
```

### Step 2: Start the broker and the recorder

**Windows:** double-click `server\start_windows.bat` (it also prints the computer's IP).
**Any system**, two terminals from the repository folder:

```bash
mosquitto -c server/mosquitto.conf -v      # terminal 1: broker
python server/recorder.py                  # terminal 2: stores to data/readings.db, serves port 8000
```

Options: `python server/recorder.py <broker-ip>`, `--no-demo` (real seat only), `--db data/test.db`.
Keep the computer awake while recording.

### Step 3: Open the phone page and test

Open `http://<computer-ip>:8000` on a phone on the same Wi-Fi.

| Do this | You should see |
|---|---|
| Sit down | **IN USE** within about 5 s |
| Stand up and leave | **LEFT** after about 20 s, with the time away counting up |
| Unplug the sensing node | **NO DATA** after about 15 s |
| Plug it back in | the correct state again after about 10 s |

### Step 4: Record ground truth (optional)

On the phone page, tap the real seat and open **Ground-truth labelling**. Press **PRESENT** when you sit
down and **ABSENT** when you leave; **BEHIND** when the seat is empty but someone is nearby, **OBJECT**
when only a bag is on the chair, **End labelling** when done. Each press adds a row to `data/labels.csv`
(`boot,start_s,end_s,truth`, times in seconds since the node was switched on). The seat-range test
in [`docs/calibration_protocol.md`](docs/calibration_protocol.md) uses these buttons.

### Step 5: Analyse

```bash
cd server
python analyse.py                      # numbers -> data/summary.md, figures -> data/figures/
python report_figures.py               # the report's data figures -> report/figures/
```

`analyse.py` also exports both tables to `data/telemetry.csv` and `data/events.csv`. Options:
`--after 2:15:45` / `--before 3:00:00` (DAY:HH:MM), `--train-days 0`, `--db <other database>`.

-----

## Running Without Hardware

`emulate_node.py` sends the same messages as the sensing node for a scripted person (sit, short break,
bag left, leave), with random radar misses and message loss, and writes the matching ground truth.

```bash
mosquitto -c server/mosquitto.conf -v                        # terminal 1
cd server && python recorder.py --db ../data/emulated/readings.db   # terminal 2
cd server && python emulate_node.py --speed 20               # terminal 3 (20x real time)
python analyse.py --db ../data/emulated/readings.db          # terminal 3, afterwards
```

-----

## Data Format

| MQTT topic | When | QoS |
|---|---|---|
| `siot/library/<NODE_ID>/telemetry` | every 5 s | 1 |
| `siot/library/<NODE_ID>/event` | when the seat state changes | 1 |

```json
{"node": "seat01", "boot": 3153272129, "seq": 3040, "uptime_s": 15120,
 "presence": "ABSENT", "absent_s": 109, "frames": 50, "target_ratio": 0.0,
 "mov_cm": 0, "mov_e": 0, "sta_cm": 0, "sta_e": 0, "det_cm": 0,
 "lux": 29.0, "temp_c": 23.1, "rh_pct": 59.0}
```

| Field | Meaning |
|---|---|
| `boot`, `seq` | power-on ID and message counter; a gap in `seq` means lost messages |
| `presence`, `absent_s` | `PRESENT` / `ABSENT` / `UNKNOWN`, and seconds since the person was last seen |
| `frames`, `target_ratio` | radar reports in the last 5 s, and the share with a person within 150 cm |
| `mov_*`, `sta_*`, `det_cm` | moving / still target distance (cm) and strength (0–100), 5 s averages |
| `lux`, `temp_c`, `rh_pct` | light, temperature, humidity (`null` if a read failed) |

`data/readings.db` has two tables, `telemetry` and `event`, with these fields plus `day` (days since
recording started) and `tod_s` (time of day in seconds). No calendar dates are stored. *(node, boot, seq)*
is unique, so repeated QoS 1 deliveries are stored once.

-----

## Troubleshooting

| Problem | Fix |
|---|---|
| `MQTT connect failed` | broker not running, wrong `MQTT_HOST`, or port 1883 blocked by the firewall |
| Mosquitto: "Only one usage of each socket address" | the Windows service is still running: `net stop mosquitto` as administrator |
| Upload: "port is busy" | close the Serial Monitor; check you picked the right port |
| OLED shows *no Wi-Fi* | move wires away from the ESP32-C3 antenna and closer to the router (the firmware already lowers transmit power and retries every 15 s) |
| OLED shows *no broker* | the broker stopped, or the computer's IP changed |
| Phone page does not open | phone not on the same Wi-Fi, or port 8000 blocked |
| Seat shows IN USE while empty | someone is within 150 cm of the radar; check it points at the chair |

-----

## Privacy and Security

  * No camera, no microphone, no identity: the radar reports only distances and signal strengths.
  * Stored data: seat state, radar summaries, light, temperature, humidity, and day + time of day.
  * Wi-Fi passwords live only in the untracked `config.h` files.
  * Prototype only: the broker is anonymous and unencrypted and the web page has no login. A real
    deployment needs MQTT accounts with per-topic permissions, TLS (port 8883) and HTTPS.
