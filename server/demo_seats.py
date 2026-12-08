"""Simulated seats for the phone app's reading-room map (demonstration only).

Only seat01 has hardware; seat02-seat16 are generated here from the clock.
They are never stored in the database or used by analyse.py, and are marked "simulated".
"""
import math
import random
import time
from datetime import datetime

# --- ROOM LAYOUT ---
# 4 rows x 4 seats: A B | aisle | C D, window along column A
COLUMNS = "ABCD"
ROWS = 4
REAL_SEATS = {"seat01": (2, "B")}  # the test desk, next to the aisle
BEHIND_SEAT = (3, "B")             # seat behind the real one: usually taken


def _layout():
    """Number the free cells seat02, seat03, ... in reading order."""
    cells = [(row, col) for row in range(1, ROWS + 1) for col in COLUMNS
             if (row, col) not in REAL_SEATS.values()]
    return {f"seat{i:02d}": cell for i, cell in enumerate(cells, start=2)}


SIM_SEATS = _layout()  # simulated node -> (row 1-4, column letter)
_cache = {}            # (node, day) -> that day's schedule


def nodes():
    return list(SIM_SEATS)


def position(node):
    """(row, column letter) of any seat on the map, real or simulated; None if not placed."""
    return REAL_SEATS.get(node) or SIM_SEATS.get(node)


def _grid_index(node):
    """Row and column as 0-3 indices."""
    row, col = SIM_SEATS[node]
    return row - 1, COLUMNS.index(col)


def _clock():
    """Today's day number and seconds since midnight."""
    now = datetime.now()
    return now, now.toordinal(), now.hour * 3600 + now.minute * 60 + now.second


# --- OCCUPANCY ---
def _busy(hour):
    """Chance a free seat gets taken at this hour (busiest early afternoon)."""
    return 0.15 + 0.75 * math.exp(-((hour - 13.5) / 3.6) ** 2)


def _session(rng, start, segments):
    """One stay of 25-150 min with a few short breaks; returns the end time."""
    t = start
    end = t + rng.uniform(25, 150) * 60
    while t < end:
        part_end = min(end, t + rng.uniform(15, 60) * 60)
        segments.append((t, part_end, "PRESENT"))
        t = part_end
        if t < end and rng.random() < 0.5:
            pause = rng.uniform(2, 12) * 60
            segments.append((t, t + pause, "ABSENT"))
            t += pause
    return t


def _schedule(node, day):
    """List of (start_s, end_s, state) for one day; the same on every request."""
    key = (node, day)
    if key in _cache:
        return _cache[key]

    rng = random.Random(f"{node}-{day}")  # seeded by seat and day
    behind = SIM_SEATS.get(node) == BEHIND_SEAT
    t, segments = 0.0, []
    while t < 86400:
        hour = t / 3600
        open_hours = 8 <= hour < 22
        if open_hours and rng.random() < (0.92 if behind else _busy(hour)):
            t = _session(rng, t, segments)
        else:
            gap = rng.uniform(5, 70) * 60
            segments.append((t, t + gap, "ABSENT"))
            t += gap

    _cache[key] = segments
    if len(_cache) > 200:  # keep memory small
        _cache.pop(next(iter(_cache)))
    return segments


def _state_at(node, day, tod):
    """(presence, seconds since a person was last seen) at a time of day."""
    segments = _schedule(node, day)
    for i, (start, end, state) in enumerate(segments):
        if not start <= tod < end:
            continue
        if state == "PRESENT":
            return state, 0
        # Empty since the end of the last PRESENT segment
        last_seen = next((seg[1] for seg in reversed(segments[:i]) if seg[2] == "PRESENT"), None)
        if last_seen is None:
            return state, int(tod + 3600 * 3)  # assume someone left before midnight
        return state, int(tod - last_seen)
    return "ABSENT", 0


# --- ENVIRONMENT ---
def _environment(node, day, tod):
    """Light, temperature and humidity, kept within the range measured at seat01."""
    row, col = _grid_index(node)
    rng = random.Random(node)
    hour = tod / 3600

    daylight = max(0.0, math.sin(math.pi * (hour - 7.5) / 10.5)) if 7.5 < hour < 18 else 0.0
    window = [1.0, 0.62, 0.38, 0.25][col]  # less daylight away from the window
    lamp = 38 + rng.uniform(-6, 6)         # ceiling light
    drift = math.sin(tod / 1700 + rng.uniform(0, 6)) * 6
    lux = max(15.0, lamp + 125 * window * daylight + drift)

    temp = (21.6 - 0.5 * row                 # cooler towards the entrance
            + 0.6 * daylight * window
            + rng.uniform(-0.4, 0.4)
            + 0.3 * math.sin(tod / 2600 + row))
    humidity = 53 + rng.uniform(-4, 4) - 3 * daylight + 2 * math.sin(tod / 3100 + col)
    return round(lux, 1), round(temp, 1), round(humidity)


# --- API ---
def seats():
    """Current state of every simulated seat, same fields as recorder.seats()."""
    _, day, tod = _clock()
    result = []
    for node in nodes():
        presence, absent_s = _state_at(node, day, tod)
        lux, temp, humidity = _environment(node, day, tod)
        row, col = SIM_SEATS[node]
        result.append({"node": node, "presence": presence, "absent_s": absent_s, "lux": lux,
                       "temp_c": temp, "rh_pct": humidity, "age_s": round(time.time() % 5, 1),
                       "label": None, "simulated": True, "row": row, "col": col})
    return result


def history(node):
    """Same shape as recorder.history(): today / typical by hour, last 120 min per minute."""
    now, day, tod = _clock()

    def occupancy(d, hour):
        """Share of 5-min samples in this hour that are PRESENT."""
        samples = [_state_at(node, d, hour * 3600 + m * 60)[0] == "PRESENT" for m in range(0, 60, 5)]
        return sum(samples) / len(samples)

    def mid_hour_lux(d, hour):
        return _environment(node, d, hour * 3600 + 1800)[0]

    today = []
    for hour in range(24):
        if hour * 3600 <= tod and 8 <= hour < 22:
            today.append({"occ": round(occupancy(day, hour), 3), "lux": mid_hour_lux(day, hour)})
        else:
            today.append(None)

    # Typical: mean of the previous 7 days
    typical = []
    for hour in range(24):
        if not 8 <= hour < 22:
            typical.append(None)
            continue
        occ = sum(occupancy(day - k, hour) for k in range(1, 8)) / 7
        typical.append({"occ": round(occ, 3), "lux": mid_hour_lux(day, hour)})

    recent = []
    for minutes_ago in range(119, -1, -1):
        t = tod - minutes_ago * 60
        recent.append(None if t < 0 else float(_state_at(node, day, t)[0] == "PRESENT"))

    return {"node": node, "hour": now.hour, "today": today, "typical": typical,
            "recent": recent, "simulated": True}
