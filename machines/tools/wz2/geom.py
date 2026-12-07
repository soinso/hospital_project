import math

DECK = {1: 850.0, 2: 710.0, 3: 570.0, 4: 430.0}
EXIT_Z = 290.0
TRAY_Z = 150.0
TOP = 60.0
BOTTOM = 120.0
ANGLE = math.radians(55)
OVER = TOP / math.tan(ANGLE)
UNDER = BOTTOM / math.tan(ANGLE)
BAR_R = 10.0
RING_R = 20.0
CORNER_R = 15.0
SLOT_HALF = 30.0
LIFT = 2.5

# u: cross-slot axis, f: direction toward the landing side, w: along the slot
# support: w of the single chain loop; free: w of the free bar end
LEVELS = {
    1: dict(u="x", slot=545.0, f=-1, far=-10.0, park=40.0, land=55.0, support=-40.0, free=940.0, rings=(60.0, 840.0), clamps=(300.0, 600.0), fence=35.0),
    2: dict(u="y", slot=460.0, f=1, far=1025.0, park=995.0, land=950.0, support=10.0, free=525.0, rings=(90.0, 445.0), clamps=(200.0, 340.0), fence=970.0),
    3: dict(u="x", slot=280.0, f=1, far=605.0, park=575.0, land=525.0, support=995.0, free=480.0, rings=(900.0, 575.0), clamps=(790.0, 680.0), fence=545.0),
    4: dict(u="y", slot=725.0, f=-1, far=405.0, park=435.0, land=485.0, support=555.0, free=290.0, rings=(520.0, 325.0), clamps=(450.0, 390.0), fence=465.0),
}
TOWEL_FENCE_SHIFT = 92.5


def corners(level):
    spec = LEVELS[level]
    deck, s, f = DECK[level], spec["slot"], spec["f"]
    top, bot = deck + TOP, deck - BOTTOM
    a = (spec["far"], top)
    b = (s - f * OVER, top)
    c = (s + f * UNDER, bot)
    d = (spec["far"], bot)
    return a, b, c, d


def _unit(p, q):
    dx, dz = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dz)
    return dx / n, dz / n


def rounded(points, radius=CORNER_R, closed=False, steps=8):
    """Polyline through points with arcs at inner corners (u, z)."""
    count = len(points)
    out = []
    for i in range(count):
        p = points[i]
        if not closed and i in (0, count - 1):
            out.append(p)
            continue
        prev, nxt = points[i - 1], points[(i + 1) % count]
        d1 = _unit(p, prev)
        d2 = _unit(p, nxt)
        cos = max(-1.0, min(1.0, d1[0] * d2[0] + d1[1] * d2[1]))
        half = math.acos(cos) / 2
        if half < 1e-3:
            out.append(p)
            continue
        cut = radius / math.tan(half)
        p1 = (p[0] + d1[0] * cut, p[1] + d1[1] * cut)
        p2 = (p[0] + d2[0] * cut, p[1] + d2[1] * cut)
        bis = (d1[0] + d2[0], d1[1] + d2[1])
        bn = math.hypot(*bis)
        dist = radius / math.sin(half)
        center = (p[0] + bis[0] / bn * dist, p[1] + bis[1] / bn * dist)
        a1 = math.atan2(p1[1] - center[1], p1[0] - center[0])
        a2 = math.atan2(p2[1] - center[1], p2[0] - center[0])
        delta = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for k in range(steps + 1):
            t = a1 + delta * k / steps
            out.append((center[0] + radius * math.cos(t), center[1] + radius * math.sin(t)))
    return out


class Path:
    """Bar-center path: park on the top strand, round the slot, land on the bottom strand."""

    def __init__(self, level, land=None):
        a, b, c, d = corners(level)
        spec = LEVELS[level]
        land = spec["land"] if land is None else land
        start = (spec["park"], a[1])
        end = (land, d[1])
        self.points = rounded([start, b, c, end])
        self.cum = [0.0]
        for p, q in zip(self.points, self.points[1:]):
            self.cum.append(self.cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
        self.length = self.cum[-1]

    def at(self, s):
        s = max(0.0, min(self.length, s))
        for i in range(len(self.cum) - 1):
            if s <= self.cum[i + 1] or i == len(self.cum) - 2:
                seg = self.cum[i + 1] - self.cum[i]
                t = 0.0 if seg == 0 else (s - self.cum[i]) / seg
                p, q = self.points[i], self.points[i + 1]
                direction = _unit(p, q) if seg else (1.0, 0.0)
                return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t), direction
        return self.points[-1], (1.0, 0.0)


def to_world(level, u, z, w):
    if LEVELS[level]["u"] == "x":
        return (u, w, z)
    return (w, u, z)
