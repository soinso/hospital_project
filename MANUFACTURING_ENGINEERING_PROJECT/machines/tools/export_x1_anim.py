import json
import math
import sys
from pathlib import Path

DATA = Path(sys.argv[1])
RIG = Path(sys.argv[2])
OUT = Path(sys.argv[3])

FPS = 30
INTRO_S = 1.2
HOLD_S = 1.6
LIFT = 0.8
LAYER = 3.0
BIN_FLOOR = 31.0
CAPTIONS = {
    "intro": "วางผ้าชนขอบกั้นมุม  เซ็นเซอร์ตรวจว่ามือพ้นแล้วจึงเริ่ม",
    "p1": "แผ่นพับที่ 1 พลิกผ้าครึ่งซ้ายไปทับครึ่งขวา",
    "p2": "แผ่นพับที่ 2 พลิกผ้าครึ่งหน้าไปทับครึ่งหลัง",
    "p3": "แผ่นพับที่ 3 พลิกผ้าอีกครึ่งจากซ้ายไปขวา",
    "p4": "แผ่นพับที่ 4 พลิกผ้าอีกครึ่งจากหน้าไปหลัง",
    "door": "บานรับเปิด  ผ้าลงช่องรับกอง  เซ็นเซอร์นับ",
    "end": "พร้อมรับผ้าผืนถัดไป  รอบละประมาณ 5 วินาที",
}
KEYS = ("p1", "p2", "p3", "p4")


def sine(t):
    t = min(max(t, 0.0), 1.0)
    return 0.5 * (1 - math.cos(math.pi * t))


def rotate(point, origin, angle):
    u, z = point[0] - origin[0], point[1] - origin[1]
    a = math.radians(angle)
    return (origin[0] + u * math.cos(a) + z * math.sin(a), origin[1] - u * math.sin(a) + z * math.cos(a))


def strip(axis, points, v0, v1):
    return [axis, round(v0, 1), round(v1, 1), [round(value, 1) for p in points for value in p]]


def timeline(rows):
    spans = {}
    for name, start, end in rows:
        key = name.split()[0]
        if "fold" in name:
            spans.setdefault(key, {})["fold"] = (start, end)
        elif "return 180" in name:
            spans[key]["back"] = (start, None)
        elif "return 90" in name:
            spans[key]["back"] = (spans[key]["back"][0], end)
        elif name.startswith("door opens"):
            spans["door"] = {"open": (start, end)}
        elif name.startswith("cloth slides"):
            spans["door"]["slide"] = (start, end)
        elif name.startswith("door closes"):
            spans["door"]["close"] = (start, end)
    return spans


def angle_at(span, t):
    f0, f1 = span["fold"]
    b0, b1 = span["back"]
    if t < f0:
        return 0.0
    if t <= f1:
        return 180.0 * sine((t - f0) / (f1 - f0))
    if t <= b1:
        return 180.0 * (1 - sine((t - b0) / (b1 - b0)))
    return 0.0


def door_at(span, t):
    o0, o1 = span["open"]
    c0, c1 = span["close"]
    if t < o0:
        return 0.0
    if t <= o1:
        return 60.0 * sine((t - o0) / (o1 - o0))
    if t <= c0:
        return 60.0
    if t <= c1:
        return 60.0 * (1 - sine((t - c0) / (c1 - c0)))
    return 0.0


def build():
    data = json.loads(DATA.read_text())
    rig = json.loads(RIG.read_text())
    c = rig["consts"]
    deck, axis_z, center, quarter, half = c["deck"], c["axis_z"], c["center"], c["quarter"], c["half"]
    door_lo = c["door"][0]
    spans = timeline(data["timeline"])
    folds = [("p1", "x", center), ("p2", "y", center), ("p3", "x", quarter), ("p4", "y", quarter)]
    end_time = data["cycle_s"]
    rect = [center - half, center + half, center - half, center + half]
    states = [list(rect)]
    for _, axis, line in folds:
        r = list(states[-1])
        if axis == "x":
            r[0] = line
        else:
            r[2] = line
        states.append(r)
    captions = list(CAPTIONS.values())
    frames = []
    total = INTRO_S + end_time + HOLD_S
    for index in range(round(total * FPS) + 1):
        t = index / FPS - INTRO_S
        angles = [angle_at(spans[k], t) for k in KEYS]
        door = door_at(spans["door"], t)
        caption = "intro"
        done = sum(1 for k in KEYS if t > spans[k]["fold"][1])
        active = next((k for k in KEYS if spans[k]["fold"][0] <= t <= spans[k]["fold"][1]), None)
        h = deck + LIFT + LAYER * done
        cloth = []
        if t < 0:
            drop = sine(-t / INTRO_S)
            x0, x1, y0, y1 = states[0]
            cloth.append(strip("x", [(x0, h + 150 * drop), (x1, h + 150 * drop)], y0, y1))
        elif active:
            caption = active
            n = KEYS.index(active)
            key, axis, line = folds[n]
            x0, x1, y0, y1 = states[n]
            pivot = (line, axis_z)
            angle = angles[n]
            if axis == "x":
                moving = [rotate((x0, h), pivot, angle), rotate((line, h), pivot, angle)]
                cloth.append(strip("x", moving + [(line, h), (x1, h)], y0, y1))
            else:
                moving = [rotate((y0, h), pivot, angle), rotate((line, h), pivot, angle)]
                cloth.append(strip("y", moving + [(line, h), (y1, h)], x0, x1))
        else:
            x0, x1, y0, y1 = states[done]
            if done == 4 and t >= spans["door"]["open"][0]:
                caption = "door"
                s0, s1 = spans["door"]["slide"]
                if t <= s0:
                    pts = [rotate((x, h), (door_lo, deck - 8), door) for x in (x0, x1)]
                else:
                    k = sine((t - s0) / (s1 - s0))
                    start = [rotate((x, h), (door_lo, deck - 8), 60.0) for x in (x0, x1)]
                    goal = [(x0 + 8, BIN_FLOOR), (x1 - 8, BIN_FLOOR)]
                    pts = [(a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k) for a, b in zip(start, goal)]
                if t > end_time:
                    caption = "end"
                cloth.append(strip("x", pts, y0, y1))
            else:
                if done:
                    caption = KEYS[done - 1]
                cloth.append(strip("x", [(x0, h), (x1, h)], y0, y1))
        frames.append(dict(a=[round(v, 2) for v in angles + [door]], c=cloth, t=captions.index(CAPTIONS[caption])))
    rig_out = {k: dict(origin=v["origin"], direction=v["direction"], sign=1) for k, v in rig["pivots"].items()}
    return dict(fps=FPS, speed=0.5, rig=dict(arms=rig_out), order=list(KEYS) + ["door"], cloths={"diaper": "#ffb020"},
                tracks={"diaper": dict(title='ผ้าอ้อมใหญ่ 36"×36"  ·  พับ 4 ทบ', frames=frames, captions=captions)})


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")))
