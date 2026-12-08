"""Emulated sensing node, for testing the whole system without hardware.

Same topics, JSON fields and presence logic as the first radar-only firmware
(1 s majority vote, 2 s / 10 s confirmation). Seat "emu01"; ground truth goes to data/emulated/.

Usage:
  python recorder.py --db ../data/emulated/readings.db        (terminal 1)
  python emulate_node.py --speed 20                           (terminal 2)
  python analyse.py --db ../data/emulated/readings.db         (afterwards)
"""
import argparse
import csv
import json
import random
import time
from pathlib import Path

import paho.mqtt.client as mqtt

# --- TIMING (seconds) ---
REPORT_S = 5
VOTE_S = 1
SIT_CONFIRM_S = 2
LEAVE_CONFIRM_S = 10
FRAME_S = 0.1   # radar frame period (10 Hz)

# --- SCENARIO ---
# (end time s, desk condition, ground-truth label)
SCENARIO = [(60, "empty", "ABSENT"), (300, "seated", "PRESENT"), (320, "empty", "ABSENT"),
            (500, "seated", "PRESENT"), (560, "behind", "BEHIND"), (800, "bag", "OBJECT"),
            (900, "seated", "PRESENT"), (1000, "empty", "ABSENT")]

# Sensor model per condition:
# (chance of an in-range target per frame, still energy, distance of a body in view (0 = none), lux)
# "behind" is a person beyond the seat range: seen, but not counted
MODEL = {"seated": (0.95, 45, 65, 230), "behind": (0.03, 35, 180, 300),
         "bag": (0.02, 3, 0, 260), "empty": (0.02, 3, 0, 300)}

NODE = "emu01"
LABELS_PATH = Path(__file__).resolve().parent.parent / "data" / "emulated" / "labels.csv"


class Node:
    """State of the emulated sensing node."""

    def __init__(self, client, loss):
        self.client = client
        self.loss = loss                  # chance a message is dropped
        self.boot = random.getrandbits(32)
        self.seq = 0
        self.presence = "UNKNOWN"
        self.target_now = False           # latest vote result
        self.target_since = 0.0           # when that result last changed
        self.absent_since = 0.0
        self.frames = []                  # (target, distance, energy) in this report
        self.votes = []                   # targets in this second

    def publish(self, kind, extra, t):
        absent_s = int(t - self.absent_since) if self.presence == "ABSENT" else 0
        record = {"node": NODE, "boot": self.boot, "seq": self.seq, "uptime_s": int(t),
                  "presence": self.presence, "absent_s": absent_s, **extra}
        self.seq += 1
        if random.random() >= self.loss:  # emulate message loss
            self.client.publish(f"siot/library/{NODE}/{kind}", json.dumps(record), qos=1)
        print(kind.upper(), record)

    def read_frame(self, chance, energy, body_cm):
        """One radar frame: in-range target, reported still distance, still energy."""
        target = random.random() < chance
        seen = target or body_cm > 0
        distance = body_cm or (65 if target else 0)
        still_energy = random.gauss(energy, 6) if seen else 0.0
        self.frames.append((target, distance, still_energy))
        self.votes.append(target)

    def finish_vote(self, t):
        """1 s majority vote, then the same confirmation as the firmware."""
        voted = sum(self.votes) * 2 > len(self.votes)
        if voted != self.target_now:
            self.target_now, self.target_since = voted, t

        next_state = "PRESENT" if voted else "ABSENT"
        hold = SIT_CONFIRM_S if voted else LEAVE_CONFIRM_S
        if next_state != self.presence and t - self.target_since >= hold:
            self.presence, self.absent_since = next_state, self.target_since
            self.publish("event", {}, t)
        self.votes = []

    def send_report(self, t, condition, lux):
        count = len(self.frames)
        distance = round(sum(d for _, d, _ in self.frames) / count, 1)
        target_ratio = round(sum(tg for tg, _, _ in self.frames) / count, 2)
        moving_energy = round(random.uniform(0, 15) if condition == "seated" else 0.0, 1)
        still_energy = round(sum(e for _, _, e in self.frames) / count, 1)
        self.publish("telemetry", {
            "frames": count, "target_ratio": target_ratio,
            "mov_cm": distance, "mov_e": moving_energy,
            "sta_cm": distance, "sta_e": still_energy,
            "det_cm": distance, "lux": round(random.gauss(lux, 4), 1),
            # room climate with sensor noise only: no occupancy effect is assumed
            "temp_c": round(random.gauss(22.0, 0.2), 1),
            "rh_pct": round(random.gauss(45.0, 1.0), 1)}, t)
        self.frames = []


def write_labels(boot):
    """Ground truth in the same format as the real bench test."""
    LABELS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LABELS_PATH, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["boot", "start_s", "end_s", "truth"])
        start = 0
        for end, _, truth in SCENARIO:
            writer.writerow([boot, start, end, truth])
            start = end


def run(node, speed):
    t, next_report, next_vote = 0.0, REPORT_S, VOTE_S
    for end, condition, _ in SCENARIO:
        chance, energy, body_cm, lux = MODEL[condition]
        while t < end:
            node.read_frame(chance, energy, body_cm)
            if t >= next_vote:
                node.finish_vote(t)
                next_vote += VOTE_S
            if t >= next_report:
                node.send_report(t, condition, lux)
                next_report += REPORT_S
            t += FRAME_S
            time.sleep(FRAME_S / speed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("host", nargs="?", default="localhost")
    parser.add_argument("--speed", type=float, default=1.0, help="time acceleration factor")
    parser.add_argument("--loss", type=float, default=0.01, help="probability a message is dropped")
    args = parser.parse_args()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    node = Node(client, args.loss)
    client.connect(args.host, 1883)
    client.loop_start()

    write_labels(node.boot)
    run(node, args.speed)
    time.sleep(1)  # let the last messages go out
    client.loop_stop()


if __name__ == "__main__":
    main()
