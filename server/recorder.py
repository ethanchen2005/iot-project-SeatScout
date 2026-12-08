"""Recorder: MQTT -> validation -> SQLite, plus a local HTTP API and the phone page.

Usage:  python recorder.py [broker_host] [--db path] [--no-demo]

Phones on the same Wi-Fi open http://<computer-ip>:8000. API: /api/seats, /api/history?node=..,
/api/telemetry.csv, /api/events.csv, /label?node=..&truth=.. (ground-truth buttons).
"""
import argparse
import csv
import io
import json
import sqlite3
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import paho.mqtt.client as mqtt

import demo_seats

# --- SETTINGS ---
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "readings.db"
WEB_DIR = Path(__file__).resolve().parent / "web"
HTTP_PORT = 8000
STALE_S = 15   # no report for 15 s -> UNKNOWN, same as the OLED
DEMO = True    # add simulated seats to the API (never to the database)
DAY0 = None    # day number of the first collection day, set in main()

# --- MESSAGE FORMAT ---
COMMON = ["node", "boot", "seq", "uptime_s", "presence", "absent_s"]
TELEMETRY = COMMON + ["frames", "target_ratio", "mov_cm", "mov_e", "sta_cm", "sta_e",
                      "det_cm", "lux", "lux_ref", "temp_c", "rh_pct"]
OPTIONAL = {"lux_ref"}       # only sent by the withdrawn light-fusion firmware
TABLES = {"telemetry": TELEMETRY, "event": COMMON}
RECEIPT = ["day", "tod_s"]   # added on arrival; no calendar date is stored
PRESENCE = {"UNKNOWN", "PRESENT", "ABSENT", "OBJECT"}  # OBJECT: withdrawn light-fusion test
TRUTHS = ("PRESENT", "ABSENT", "OBJECT", "BEHIND")     # ground-truth labels

# --- STATE ---
latest = {}       # node -> (telemetry record, receive time)
open_label = {}   # node -> (boot, start_s, truth) of the interval being labelled
counts = {"stored": 0, "duplicate": 0, "invalid": 0}


# --- DATABASE ---
def connect_db():
    """Open the database, creating tables and missing columns if needed."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    for table, columns in TABLES.items():
        all_columns = columns + RECEIPT
        # UNIQUE(node, boot, seq) drops QoS 1 duplicates
        db.execute(f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY, "
                   f"{', '.join(all_columns)}, UNIQUE(node, boot, seq))")
        existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for col in all_columns:  # upgrade an older database
            if col not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    return db


def load_day0():
    """Day number of collection day 0, kept outside the database (data/day0.txt, not in git)."""
    path = DB_PATH.parent / "day0.txt"
    if not path.exists():
        path.write_text(str(date.today().toordinal()))
    return int(path.read_text())


def receipt_time(now):
    """(day since collection started, seconds since midnight)."""
    return now.toordinal() - DAY0, now.hour * 3600 + now.minute * 60 + now.second


# --- MQTT ---
def in_range(value, low, high):
    return value is None or low <= value <= high


def validate(record, columns):
    """Return a clean row, or None if the message is malformed."""
    if not isinstance(record, dict):
        return None
    if not all(k in record for k in columns if k not in OPTIONAL):
        return None
    if not isinstance(record["node"], str) or record["presence"] not in PRESENCE:
        return None
    if not all(isinstance(record[k], int) for k in ("boot", "seq", "uptime_s")):
        return None

    # Values outside the sensor's range are invalid observations -> NULL
    if not in_range(record.get("lux"), 0, 54613):     # BH1750
        record["lux"] = None
    if not in_range(record.get("temp_c"), 0, 50):     # DHT11
        record["temp_c"] = None
    if not in_range(record.get("rh_pct"), 20, 90):    # DHT11
        record["rh_pct"] = None
    return [record.get(k) for k in columns]


def parse_json(payload):
    try:
        return json.loads(payload)
    except ValueError:
        return None


def on_connect(client, userdata, flags, reason_code, properties):
    print(f"MQTT connected ({reason_code})")
    client.subscribe([("siot/library/+/telemetry", 1), ("siot/library/+/event", 1)])


def on_message(client, db, msg):
    table = msg.topic.rsplit("/", 1)[-1]  # "telemetry" or "event"
    columns = TABLES[table]
    record = parse_json(msg.payload)
    row = validate(record, columns)
    if row is None:
        counts["invalid"] += 1
        print("INVALID", msg.topic, msg.payload[:80])
        return

    row += list(receipt_time(datetime.now()))
    all_columns = columns + RECEIPT
    placeholders = ",".join("?" * len(all_columns))
    cursor = db.execute(f"INSERT OR IGNORE INTO {table} ({','.join(all_columns)}) "
                        f"VALUES ({placeholders})", row)
    db.commit()

    stored = cursor.rowcount > 0  # 0 rows: duplicate
    counts["stored" if stored else "duplicate"] += 1
    if table == "telemetry":
        latest[record["node"]] = (record, time.monotonic())
    print(table.upper() if stored else "DUPLICATE", row)


# --- API: SEATS ---
def seat_entry(node, record, received_at):
    """One real seat as shown in the app."""
    age = time.monotonic() - received_at
    entry = {"node": node,
             "presence": record["presence"] if age < STALE_S else "UNKNOWN",
             "absent_s": record["absent_s"], "lux": record["lux"],
             "temp_c": record["temp_c"], "rh_pct": record["rh_pct"],
             "age_s": round(age, 1),
             "label": open_label.get(node, (None, None, None))[2],
             "simulated": False}
    position = demo_seats.position(node)
    if position:
        entry["row"], entry["col"] = position
    return entry


def seats():
    result = [seat_entry(node, record, received_at)
              for node, (record, received_at) in sorted(latest.items())]
    if DEMO:
        result += [seat for seat in demo_seats.seats() if seat["node"] not in latest]
    return result


# --- API: HISTORY ---
VALID = "presence IN ('PRESENT','ABSENT','OBJECT')"


def by_hour(db, node, where, args):
    """Per hour of day: share of valid reports that were PRESENT, and mean light."""
    rows = db.execute(f"SELECT tod_s / 3600, AVG(presence = 'PRESENT'), AVG(lux) FROM telemetry "
                      f"WHERE node = ? AND {VALID} AND {where} GROUP BY tod_s / 3600",
                      (node, *args))
    hours = [None] * 24
    for hour, occupancy, lux in rows:
        hours[int(hour)] = {"occ": round(occupancy, 3),
                            "lux": None if lux is None else round(lux, 1)}
    return hours


def last_two_hours(db, node, today, tod):
    """Per minute over the last 120 minutes: share PRESENT (None = no data)."""
    rows = db.execute(f"SELECT (? - tod_s) / 60, AVG(presence = 'PRESENT') FROM telemetry "
                      f"WHERE node = ? AND {VALID} AND day = ? AND tod_s > ? - 7200 "
                      f"GROUP BY (? - tod_s) / 60", (tod, node, today, tod, tod))
    minutes = [None] * 120
    for minutes_ago, occupancy in rows:
        if 0 <= minutes_ago < 120:
            minutes[119 - int(minutes_ago)] = round(occupancy, 3)
    return minutes


def history(node):
    """Usage pattern for one seat: today and typical by hour, plus the last 2 h."""
    if DEMO and node in demo_seats.nodes() and node not in latest:
        return demo_seats.history(node)

    now = datetime.now()
    today, tod = receipt_time(now)
    db = sqlite3.connect(DB_PATH)
    recent = last_two_hours(db, node, today, tod)
    result = {"node": node, "hour": now.hour,
              "today": by_hour(db, node, "day = ?", (today,)),
              "typical": by_hour(db, node, "1", ()),   # all days
              "recent": recent}
    db.close()
    return result


# --- API: CSV EXPORT AND LABELS ---
def table_csv(table):
    db = sqlite3.connect(DB_PATH)
    columns = TABLES[table] + RECEIPT
    cursor = db.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY id")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    writer.writerows(cursor)
    return buffer.getvalue()


def save_label(boot, start_s, end_s, truth):
    """Append one finished interval to labels.csv (next to the database)."""
    path = DB_PATH.parent / "labels.csv"
    is_new = not path.exists()
    with open(path, "a", newline="") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["boot", "start_s", "end_s", "truth"])
        writer.writerow([boot, start_s, end_s, truth])


def add_label(node, truth):
    """Close the open interval for this node (if any) and open a new one."""
    record, received_at = latest[node]
    # Node uptime now, estimated from its last report
    now = round(record["uptime_s"] + time.monotonic() - received_at, 1)
    previous = open_label.pop(node, None)
    if previous and previous[0] == record["boot"]:
        boot, start_s, old_truth = previous
        save_label(boot, start_s, now, old_truth)
    if truth in TRUTHS:
        open_label[node] = (record["boot"], now, truth)


def page():
    """Phone app; read on every request so edits show on reload."""
    return (WEB_DIR / "index.html").read_text(encoding="utf-8")


# --- HTTP SERVER ---
class Api(BaseHTTPRequestHandler):
    ROUTES = {
        "/": ("text/html", page),
        "/api/seats": ("application/json", lambda: json.dumps(seats())),
        "/api/telemetry.csv": ("text/csv", lambda: table_csv("telemetry")),
        "/api/events.csv": ("text/csv", lambda: table_csv("event")),
    }

    def query(self, url, key):
        return parse_qs(url.query).get(key, [""])[0]

    def handle_label(self, url):
        """Ground-truth button: record the label, then go back to the page."""
        node, truth = self.query(url, "node"), self.query(url, "truth")
        if node in latest and truth in TRUTHS + ("END",):
            add_label(node, truth)
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def send_body(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/label":
            self.handle_label(url)
            return

        if url.path == "/api/history":
            node = self.query(url, "node")
            content_type, make_body = "application/json", lambda: json.dumps(history(node))
            found = True
        else:
            not_found = ("text/plain", lambda: "not found")
            content_type, make_body = self.ROUTES.get(url.path, not_found)
            found = url.path in self.ROUTES
        self.send_body(200 if found else 404, content_type, make_body().encode())

    def log_message(self, *args):
        pass  # keep the console for MQTT messages


# --- MAIN ---
def main():
    global DB_PATH, DAY0, DEMO
    parser = argparse.ArgumentParser()
    parser.add_argument("host", nargs="?", default="localhost")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--no-demo", action="store_true", help="do not add simulated seats to the app")
    args = parser.parse_args()
    DEMO = not args.no_demo
    DB_PATH = args.db.resolve()
    db = connect_db()
    DAY0 = load_day0()

    # HTTP API in a background thread
    server = ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"API on http://0.0.0.0:{HTTP_PORT}")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, userdata=db)
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=5)  # rejoin within 5 s after a broker outage
    client.connect(args.host, 1883)
    try:
        client.loop_forever()
    finally:
        print("Recorder stats:", counts)


if __name__ == "__main__":
    main()
