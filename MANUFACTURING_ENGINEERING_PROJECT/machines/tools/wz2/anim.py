import json
import math
import sys
from pathlib import Path as FsPath

import numpy as np

from geom import BAR_R, DECK, EXIT_Z, LEVELS, LIFT, SLOT_HALF, TOWEL_FENCE_SHIFT, TRAY_Z, Path, corners

FPS = 30
CHUTE = ((410.0, 172.0), (990.0, 395.0))

HINGES = {
    "flap3": dict(origin=[450.0, 0.0, DECK[3] - 4], direction=[0, 1, 0], open=20.0),
    "flap4": dict(origin=[540.0, 0.0, DECK[4] - 4], direction=[0, 1, 0], open=28.0),
    "flapx": dict(origin=[0.0, 770.0, EXIT_Z - 4], direction=[1, 0, 0], open=18.0),
}
ORDER = ["bar1", "bar2", "bar3", "bar4", "clamp1", "clamp2", "clamp3", "clamp4", "fence2", "flap3", "flap4", "flapx"]
CLAMP_REACH = 40.0
CLAMP_HOST = {"clamp2": "flap3", "clamp4": "flapx"}


def _clamp_rig():
    from model import clamp_hinge, FINGER
    rigs, signs = {}, {}
    decks = {1: DECK[2], 2: DECK[3], 3: DECK[4], 4: EXIT_Z}
    for lv, deck_z in decks.items():
        spec = LEVELS[lv]
        hu, hz = clamp_hinge(lv, deck_z)
        origin = [hu, 0.0, hz] if spec["u"] == "x" else [0.0, hu, hz]
        direction = [0, 1, 0] if spec["u"] == "x" else [1, 0, 0]
        rigs[f"clamp{lv}"] = dict(origin=origin, direction=direction)
        tip = np.array([hu, 0.0, hz + FINGER]) if spec["u"] == "x" else np.array([0.0, hu, hz + FINGER])
        moved = rot(direction, 90) @ (tip - np.array(origin)) + np.array(origin)
        across = moved[0] if spec["u"] == "x" else moved[1]
        signs[f"clamp{lv}"] = 1.0 if (across - hu) * -spec["f"] > 0 else -1.0
    return rigs, signs


def rot(direction, degrees):
    d = np.array(direction, float)
    d /= np.linalg.norm(d)
    a = math.radians(degrees)
    k = np.array([[0, -d[2], d[1]], [d[2], 0, -d[0]], [-d[1], d[0], 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def _sign(name):
    """Angle sign that lowers the free edge of each flap."""
    h = HINGES[name]
    o = np.array(h["origin"])
    probe = {"flap3": [15.0, 700.0, o[2]], "flap4": [280.0, 800.0, o[2]], "flapx": [400.0, 420.0, o[2]]}[name]
    p = rot(h["direction"], 10) @ (np.array(probe) - o) + o
    return 1.0 if p[2] < probe[2] else -1.0


SIGNS = {name: _sign(name) for name in HINGES}
CLAMP_RIG, CLAMP_SIGN = _clamp_rig()


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def frames(seconds):
    return max(2, round(seconds * FPS))


class State:
    def __init__(self):
        self.bar = {lv: (0.0, 0.0) for lv in LEVELS}  # (du, dz)
        self.clamp = {lv: 0.0 for lv in LEVELS}  # 0 retracted .. 1 extended
        self.fence = 0.0
        self.flap = {name: 0.0 for name in HINGES}  # 0 flat .. 1 open

    def flap_angle(self, name):
        return SIGNS[name] * HINGES[name]["open"] * self.flap[name]

    def nodes(self):
        out = []
        for lv in LEVELS:
            du, dz = self.bar[lv]
            out.append([0.0, *_vec(lv, du, dz)])
        for lv in LEVELS:
            name = f"clamp{lv}"
            spec = CLAMP_RIG[name]
            host = CLAMP_HOST.get(name)
            host_angle = self.flap_angle(host) if host else 0.0
            if host and abs(host_angle) > 1e-6:
                h = HINGES[host]
                out.append([round(host_angle, 3), 0.0, 0.0, 0.0, *h["direction"], *h["origin"]])
                continue
            angle = CLAMP_SIGN[name] * 90.0 * self.clamp[lv]
            shift = self.fence if lv == 1 else 0.0
            out.append([round(angle, 3), round(shift, 2), 0.0, 0.0])
        out.append([0.0, round(self.fence, 2), 0.0, 0.0])
        for name in HINGES:
            out.append([round(self.flap_angle(name), 3), 0.0, 0.0, 0.0])
        return out


def _vec(level, du, dz):
    if LEVELS[level]["u"] == "x":
        return [round(du, 2), 0.0, round(dz, 2)]
    return [0.0, round(du, 2), round(dz, 2)]


def strip(axis, section, v0, v1):
    flat = [round(float(value), 1) for point in section for value in point]
    return [axis, round(v0, 1), round(v1, 1), flat]


def flat_section(a, b, z, n=24):
    return [(a + (b - a) * i / (n - 1), z) for i in range(n)]


class Fold:
    def __init__(self, level, rect_u, rect_v, land):
        spec = LEVELS[level]
        self.level = level
        self.axis = spec["u"]
        self.f = spec["f"]
        self.s = spec["slot"]
        self.deck = DECK[level]
        self.floor = (DECK[level + 1] if level < 4 else EXIT_Z) + LIFT
        self.a, self.b = rect_u
        self.v = rect_v
        self.h = (self.s - self.a, self.b - self.s)
        self.path = Path(level, land)
        self.park = self.path.points[0]
        self.land = land
        self.contact = False
        self.through = None

    def section(self, s):
        """Cloth section when the bar has travelled s along its path."""
        (pu, pz), (du, dz) = self.path.at(s)
        top = self.deck + LIFT
        if not self.contact and pz - BAR_R <= top + 0.5 and abs(pu - self.s) < SLOT_HALF + 25:
            self.contact = True
        if not self.contact:
            return flat_section(self.a, self.b, top), (pu, pz)
        lead = 0.9 * BAR_R
        q = (pu + du * lead, pz - BAR_R - 1)
        halves = []
        all_through = True
        for side, h in ((-1, self.h[0]), (1, self.h[1])):
            e = (self.s + side * SLOT_HALF, top)
            dist = math.hypot(q[0] - e[0], q[1] - e[1])
            if h - dist > 0:
                all_through = False
                pts = [q, e, (e[0] + side * (h - dist), top)]
                halves.append(_resample(pts, 12))
            else:
                halves.append(None)
        if all_through and self.through is None:
            self.through = s
        settle = 0.0 if self.through is None else ease((s - self.through) / 160.0)
        for i, (side, h) in enumerate(((-1, self.h[0]), (1, self.h[1]))):
            if halves[i] is not None:
                continue
            e = (self.s + side * SLOT_HALF, top)
            de = np.array([e[0] - q[0], e[1] - q[1]])
            de /= np.linalg.norm(de)
            d = (1 - settle) * de + settle * np.array([-self.f, 0.0])
            d /= np.linalg.norm(d)
            pts = []
            for k in range(12):
                t = h * k / 11
                pts.append((q[0] + d[0] * t, max(self.floor, q[1] + d[1] * t)))
            halves[i] = pts
        left, right = halves
        right = [(u, z + 1.5) for u, z in right]
        return list(reversed(left)) + right[1:], (pu, pz)

    def final(self):
        fold = self.land + self.f * BAR_R
        h = max(self.h)
        a, b = sorted((fold, fold - self.f * h))
        return (a, b)


def _resample(pts, n):
    seg = [math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts, pts[1:])]
    total = sum(seg) or 1.0
    out = []
    for k in range(n):
        target = total * k / (n - 1)
        acc = 0.0
        for (p, q), l in zip(zip(pts, pts[1:]), seg):
            if target <= acc + l or (p, q) == (pts[-2], pts[-1]):
                t = 0.0 if l == 0 else min(1.0, (target - acc) / l)
                out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
                break
            acc += l
    return out


class Track:
    def __init__(self):
        self.state = State()
        self.frames = []
        self.captions = []

    def caption(self, text):
        if not self.captions or self.captions[-1] != text:
            self.captions.append(text)
        return len(self.captions) - 1

    def add(self, cloth, text):
        self.frames.append(dict(n=self.state.nodes(), c=cloth, t=self.caption(text)))


def run(kind):
    plan = PLANS[kind]
    track = Track()
    st = track.state
    rect_u = {"x": plan["x"], "y": plan["y"]}
    first = "โหมดผ้าเช็ดมือ  ขอบกั้นชั้น 2 เลื่อนออก 92.5 มม." if kind == "towel" else "วางผ้าให้ตรงสติกเกอร์  แล้วกดปุ่มเริ่มพร้อมกันสองมือ"
    n = frames(2.0)
    for i in range(n):
        t = i / (n - 1)
        if kind == "towel":
            st.fence = TOWEL_FENCE_SHIFT * ease(t * 1.5)
        z = DECK[1] + LIFT + 120 * (1 - ease(t * 1.6))
        track.add([strip("x", flat_section(*rect_u["x"], z), *rect_u["y"])], first)
    for level, text in plan["folds"]:
        spec = LEVELS[level]
        axis = spec["u"]
        other = "y" if axis == "x" else "x"
        land = spec["land"] + (TOWEL_FENCE_SHIFT if kind == "towel" and level == 1 else 0.0)
        fold = Fold(level, rect_u[axis], rect_u[other], land)
        park = fold.park
        dur = 0.5 + fold.path.length / 420.0
        n = frames(dur)
        for i in range(n):
            s = fold.path.length * ease(i / (n - 1))
            section, (pu, pz) = fold.section(s)
            st.bar[level] = (pu - park[0], pz - park[1])
            if level > 1:
                st.clamp[level - 1] = max(0.0, 1.0 - i / max(1, frames(0.3)))
            track.add([strip(axis, section, *rect_u[other])], text)
        floor = fold.floor
        final_u = fold.final()
        flat = strip(axis, flat_section(*final_u, floor), *rect_u[other])
        for i in range(frames(0.4)):
            st.clamp[level] = ease(i / (frames(0.4) - 1))
            track.add([flat], text + "  ตัวหนีบจับผ้า")
        n = frames(0.6 + fold.path.length / 700.0)
        for i in range(n):
            s = fold.path.length * (1 - ease(i / (n - 1)))
            (pu, pz), _ = fold.path.at(s)
            st.bar[level] = (pu - park[0], pz - park[1])
            track.add([flat], text + "  แท่งดันกลับที่จอด")
        rect_u[axis] = final_u
    exit_track(track, kind, rect_u)
    return dict(title=plan["title"], frames=track.frames, captions=track.captions)


def _rotate_section(axis, section, hinge, angle):
    r = rot(HINGES[hinge]["direction"], angle)
    o = np.array(HINGES[hinge]["origin"])
    out = []
    for u, z in section:
        p = np.array([u, 0.0, z]) if axis == "x" else np.array([0.0, u, z])
        q = r @ (p - o) + o
        out.append((q[0] if axis == "x" else q[1], q[2]))
    return out


def chute_z(y):
    (y0, z0), (y1, z1) = CHUTE
    return z0 + (y - y0) * (z1 - z0) / (y1 - y0) + LIFT


def exit_track(track, kind, rect_u):
    st = track.state
    if kind == "diaper":
        hinge, clamp, axis, release = "flapx", 4, "y", "บานรับใต้ชั้น 4 เอียงลง  ผ้าไถลลงถาดรับกอง"
        z0 = EXIT_Z + LIFT
        tray_u = (150.0, 150.0 + (rect_u["y"][1] - rect_u["y"][0]))
        tray_v = rect_u["x"]
    elif kind == "pillow":
        hinge, clamp, axis, release = "flap3", 2, "x", "บานชั้น 3 เอียงลง  ผ้าไถลลงรางด้านซ้ายไปถาด"
        z0 = DECK[3] + LIFT
    else:
        hinge, clamp, axis, release = "flap4", 3, "x", "บานชั้น 4 เอียงลง  ผ้าไถลลงรางด้านซ้ายไปถาด"
        z0 = DECK[4] + LIFT
    other = "y" if axis == "x" else "x"
    base = flat_section(*rect_u[axis], z0)
    for i in range(frames(0.4)):
        st.clamp[clamp] = 1 - ease(i / (frames(0.4) - 1))
        track.add([strip(axis, base, *rect_u[other])], release)
    n = frames(0.9)
    for i in range(n):
        st.flap[hinge] = ease(i / (n - 1))
        section = _rotate_section(axis, base, hinge, st.flap_angle(hinge))
        track.add([strip(axis, section, *rect_u[other])], release)
    tilted = _rotate_section(axis, base, hinge, st.flap_angle(hinge))
    if kind == "diaper":
        final = flat_section(*tray_u, TRAY_Z + LIFT)
        n = frames(0.7)
        for i in range(n):
            t = ease(i / (n - 1))
            section = [(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in zip(tilted, final)]
            track.add([strip("y", section, *tray_v)], release)
        rest = [strip("y", final, *tray_v)]
    else:
        width = rect_u["x"][1] - rect_u["x"][0]
        length = rect_u["y"][1] - rect_u["y"][0]
        x0 = -100.0 if kind == "pillow" else 100.0
        v = (x0, x0 + width)
        y_top = rect_u["y"]
        n = frames(0.35)
        for i in range(n):
            track.add([strip(axis, tilted, *rect_u[other])] if i < n // 2 else [strip("y", [(y, chute_z(y)) for y in np.linspace(*y_top, 24)], *v)], release)
        n = frames(1.0)
        for i in range(n):
            t = ease(i / (n - 1))
            lo = y_top[0] + (410.0 - y_top[0]) * t
            pts = [(y, chute_z(y)) for y in np.linspace(lo, lo + length, 24)]
            track.add([strip("y", pts, *v)], release)
        start = [(y, chute_z(y)) for y in np.linspace(410.0, 410.0 + length, 24)]
        final = flat_section(405.0 - length, 405.0, TRAY_Z + LIFT)
        n = frames(0.5)
        for i in range(n):
            t = ease(i / (n - 1))
            section = [(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in zip(start, final)]
            track.add([strip("y", section, *v)], release)
        rest = [strip("y", final, *v)]
    n = frames(0.7)
    for i in range(n):
        st.flap[hinge] = 1 - ease(i / (n - 1))
        track.add(rest, release)
    for _ in range(frames(1.4)):
        track.add(rest, "ผ้าที่พับเสร็จลงถาดรับกอง  Sensor นับ  ครบ 10 ชิ้นมีเสียงเตือน")


PLANS = {
    "diaper": dict(
        title='ผ้าอ้อมใหญ่ 36"×36"  ·  พับ 4 ทบ  ·  ชั้น 1-2-3-4 แล้วลงถาด',
        x=(75.0, 1015.0), y=(-10.0, 930.0),
        folds=[(1, "ทบที่ 1  ชั้น 1  โซ่พาแท่งดันกดผ้าลงร่อง แล้วพาไปวางชนขอบกั้นชั้น 2"),
               (2, "ทบที่ 2  ชั้น 2  แท่งดันพาผ้าไปวางชนขอบกั้นด้านหลังชั้น 3"),
               (3, "ทบที่ 3  ชั้น 3  แท่งดันพาผ้าไปวางชนขอบกั้นชั้น 4"),
               (4, "ทบที่ 4  ชั้น 4  แท่งดันพาผ้าไปวางบนบานรับใต้ชั้น 4")]),
    "pillow": dict(
        title='ปลอกหมอนใหญ่สีขาว 18"×27"  ·  พับ 2 ทบ  ·  ชั้น 1-2 แล้วลงถาด',
        x=(180.5, 909.5), y=(182.0, 738.0),
        folds=[(1, "ทบที่ 1  ชั้น 1  แท่งดันพาผ้าไปวางชนขอบกั้นชั้น 2"),
               (2, "ทบที่ 2  ชั้น 2  แท่งดันพาผ้าไปวางชนขอบกั้นด้านหลังชั้น 3")]),
    "towel": dict(
        title='ผ้าเช็ดมือมีหู 36"  ·  พับ 3 ทบ ก-ข-ก  ·  ชั้น 1-2-3 แล้วลงถาด',
        x=(240.0, 850.0), y=(155.0, 765.0),
        folds=[(1, "ทบที่ 1  ชั้น 1  แท่งดันพาผ้าไปวางชนขอบกั้นที่เลื่อนออกมา"),
               (2, "ทบที่ 2  ชั้น 2  แท่งดันพาผ้าไปวางชนขอบกั้นด้านหลังชั้น 3"),
               (3, "ทบที่ 3  ชั้น 3  แท่งดันพาผ้าไปวางชนขอบกั้นชั้น 4")]),
}


def rig():
    nodes = {}
    for name in ORDER:
        if name in CLAMP_RIG:
            nodes[name] = CLAMP_RIG[name]
        elif name in HINGES:
            nodes[name] = dict(origin=HINGES[name]["origin"], direction=HINGES[name]["direction"])
        else:
            nodes[name] = dict(origin=[0.0, 0.0, 0.0], direction=[0, 0, 1])
    return nodes


if __name__ == "__main__":
    out = FsPath(sys.argv[1])
    data = dict(
        fps=FPS, speed=1.0, version=2, nodeOrder=ORDER, rig=dict(nodes=rig()),
        cloths={"diaper": "#ffd140", "pillow": "#4d99ff", "towel": "#ff734d"},
        tracks={kind: run(kind) for kind in ("diaper", "pillow", "towel")},
    )
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    for k, t in data["tracks"].items():
        print(k, len(t["frames"]), "frames", round(len(t["frames"]) / FPS, 1), "s")
