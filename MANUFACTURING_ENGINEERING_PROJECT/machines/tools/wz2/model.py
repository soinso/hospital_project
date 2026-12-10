import math

import cadquery as cq
from shapely.geometry import LineString, Polygon

from geom import (BAR_R, CORNER_R, DECK, EXIT_Z, LEVELS, RING_R, SLOT_HALF, TRAY_Z, corners, rounded)

T = 4.0  # deck thickness
COLORS = {
    "frame": "#8a8f98", "deck": "#d9dde3", "flap": "#c9d3de", "fence": "#6f7a88", "chain": "#2f343b",
    "sprocket": "#59616d", "plate": "#cfe8ff", "motor": "#3d4450", "bar": "#1b6e3a", "ring": "#151515",
    "clamp": "#e07b00", "chute": "#c4ccd6", "tray": "#9fb3c8", "box": "#f2f2f2", "green": "#2fa84f",
    "yellow": "#f2c230", "red": "#d63b3b", "sensor": "#444b55",
}

parts = []  # (node, color key, shape)


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def cyl(p, q, r):
    v = cq.Vector(*q) - cq.Vector(*p)
    return cq.Workplane(cq.Plane(origin=p, xDir=_perp(v), normal=v)).circle(r).extrude(v.Length)


def _perp(v):
    a = cq.Vector(1, 0, 0) if abs(v.x) < 0.9 * v.Length else cq.Vector(0, 1, 0)
    return v.cross(a).normalized()


def plane_solid(level, polygon, w0, w1):
    """polygon: shapely Polygon in (u, z) of a level; extruded across w0..w1."""
    lo, hi = min(w0, w1), max(w0, w1)
    if LEVELS[level]["u"] == "x":
        wp = cq.Workplane("XZ", origin=(0, 0, 0))  # local x=X, local y=Z, normal -Y
        solid = _poly(wp, polygon).extrude(hi - lo).translate((0, hi, 0))
    else:
        wp = cq.Workplane("YZ")  # local x=Y, local y=Z, normal +X
        solid = _poly(wp, polygon).extrude(hi - lo).translate((lo, 0, 0))
    return solid


def _poly(wp, polygon):
    ext = list(polygon.exterior.coords)[:-1]
    solid = wp.polyline(ext).close()
    return solid


def plane_band(level, polygon, w0, w1):
    lo, hi = min(w0, w1), max(w0, w1)
    outer = plane_solid(level, Polygon(polygon.exterior), lo, hi)
    for hole in polygon.interiors:
        outer = outer.cut(plane_solid(level, Polygon(hole), lo - 1, hi + 1))
    return outer


def world(level, u, z, w):
    return (u, w, z) if LEVELS[level]["u"] == "x" else (w, u, z)


def add(node, color, shape):
    parts.append((node, color, shape))


def arc_centers(points, radius=CORNER_R):
    centers = []
    count = len(points)
    for i in range(count):
        p, prev, nxt = points[i], points[i - 1], points[(i + 1) % count]
        d1 = _u(p, prev)
        d2 = _u(p, nxt)
        half = math.acos(max(-1, min(1, d1[0] * d2[0] + d1[1] * d2[1]))) / 2
        bis = (d1[0] + d2[0], d1[1] + d2[1])
        n = math.hypot(*bis)
        dist = radius / math.sin(half)
        centers.append((p[0] + bis[0] / n * dist, p[1] + bis[1] / n * dist))
    return centers


def _u(p, q):
    dx, dz = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dz)
    return dx / n, dz / n


def side(level):
    spec = LEVELS[level]
    return 1 if spec["free"] > spec["support"] else -1


def chain_loop(level):
    spec = LEVELS[level]
    loop = corners(level)
    path = rounded(list(loop), closed=True)
    ring = LineString(path + [path[0]])
    band = ring.buffer(4, cap_style=2, join_style=2)
    ws = spec["support"]
    add("static", "chain", plane_band(level, band, ws - 3, ws + 3))
    sg = side(level)
    for i, (cu, cz) in enumerate(arc_centers(list(loop))):
        add("static", "sprocket", cyl(world(level, cu, cz, ws - 4), world(level, cu, cz, ws + 4), CORNER_R - 1))
        add("static", "sprocket", cyl(world(level, cu, cz, ws - sg * 10), world(level, cu, cz, ws + sg * 4), 4))
        if i == 0:
            add("static", "motor", cyl(world(level, cu, cz, ws - sg * 11), world(level, cu, cz, ws - sg * 46), 18))
            add("static", "motor", cyl(world(level, cu, cz, ws - sg * 46), world(level, cu, cz, ws - sg * 96), 16))
    plate = Polygon(loop).buffer(26, join_style=1)
    hole = Polygon(loop).buffer(-30, join_style=2)
    shape = plate.difference(hole) if not hole.is_empty else plate
    add("static", "plate", plane_band(level, shape, ws - sg * 7, ws - sg * 10))


def bar(level):
    spec = LEVELS[level]
    a, b, c, d = corners(level)
    u, z = spec["park"], a[1]
    ws, wf = spec["support"], spec["free"]
    sg = side(level)
    node = f"bar{level}"
    add(node, "bar", cyl(world(level, u, z, ws + sg * 5), world(level, u, z, wf), BAR_R))
    add(node, "bar", cyl(world(level, u, z, ws + sg * 5), world(level, u, z, ws + sg * 16), 12))
    add(node, "bar", cyl(world(level, u, z, ws - sg * 3), world(level, u, z, ws + sg * 5), 3))
    for wr in spec["rings"]:
        add(node, "ring", cyl(world(level, u, z, wr - 10), world(level, u, z, wr + 10), RING_R))


def slot_cut(level, deck_solid, w0, w1):
    spec = LEVELS[level]
    s = spec["slot"]
    z = DECK[level]
    lo, hi = min(w0, w1), max(w0, w1)
    if spec["u"] == "x":
        return deck_solid.cut(box(s - SLOT_HALF, s + SLOT_HALF, lo, hi, z - T - 1, z + 1))
    return deck_solid.cut(box(lo, hi, s - SLOT_HALF, s + SLOT_HALF, z - T - 1, z + 1))


FINGER = 13.0


def clamp_hinge(level, deck_z):
    spec = LEVELS[level]
    return spec["fence"] - spec["f"] * 3.5, deck_z + 4.0


def clamp(level, node, deck_z):
    """Short hinged fingers at the fence face, modelled open (standing up against the fence)."""
    spec = LEVELS[level]
    f = spec["f"]
    hu, hz = clamp_hinge(level, deck_z)
    u0, u1 = sorted((hu - f * 1.5, hu + f * 1.5))
    for wc in spec["clamps"]:
        lo, hi = wc - 15, wc + 15
        z0, z1 = hz, hz + FINGER
        add(node, "clamp", box(u0, u1, lo, hi, z0, z1) if spec["u"] == "x" else box(lo, hi, u0, u1, z0, z1))
        add(node, "clamp", cyl(world(level, hu, hz, wc - 18), world(level, hu, hz, wc + 18), 2.5))


def decks():
    # deck 1: full top with slot along Y
    d1 = box(0, 1000, 0, 1000, DECK[1] - T, DECK[1])
    d1 = d1.cut(box(515, 575, -1, 960, DECK[1] - T - 1, DECK[1] + 1))
    add("static", "deck", d1)
    # deck 2
    d2 = box(15, 1000, 0, 1000, DECK[2] - T, DECK[2])
    d2 = d2.cut(box(14, 545, 430, 490, DECK[2] - T - 1, DECK[2] + 1))
    add("static", "deck", d2)
    # deck 3: fixed part and flap (X 15..450, Y 560..990)
    d3 = box(15, 590, 400, 990, DECK[3] - T, DECK[3])
    d3 = d3.cut(box(250, 310, 460, 991, DECK[3] - T - 1, DECK[3] + 1))
    flap3 = d3.intersect(box(15, 447, 560, 990, DECK[3] - T - 1, DECK[3] + 1))
    fixed3 = d3.cut(box(15, 450, 560, 991, DECK[3] - T - 1, DECK[3] + 1))
    add("static", "deck", fixed3)
    add("flap3", "flap", flap3)
    # deck 4: fixed part and flap (X 280..540, Y 600..990)
    d4 = box(280, 550, 450, 990, DECK[4] - T, DECK[4])
    d4 = d4.cut(box(279, 551, 695, 755, DECK[4] - T - 1, DECK[4] + 1))
    region = box(280, 540, 600, 991, DECK[4] - T - 1, DECK[4] + 1)
    add("static", "deck", d4.cut(region))
    add("flap4", "flap", d4.intersect(box(280, 537, 600, 990, DECK[4] - T - 1, DECK[4] + 1)))
    # exit plate flap, hinged at Y 770
    add("flapx", "flap", box(285, 550, 420, 767, EXIT_Z - T, EXIT_Z))


def fences():
    # deck 2 movable fence (face X 35), gap where bar 2 passes the slot
    for y0, y1 in ((0, 400), (480, 960)):
        add("fence2", "fence", box(20, 35, y0, y1, DECK[2], DECK[2] + 30))
    # deck 3 fence (face Y 970) split: on flap X 20..450, fixed X 450..515, gap X 250..320
    for x0, x1, node in ((20, 225, "flap3"), (335, 445, "flap3"), (450, 515, "static")):
        add(node, "fence", box(x0, x1, 970, 985, DECK[3], DECK[3] + 30))
    # deck 4 fence (face X 545), gap Y 690..760
    for y0, y1 in ((480, 680), (770, 985)):
        add("static", "fence", box(545, 550, y0, y1, DECK[4], DECK[4] + 30))


def chute_and_tray():
    # chute under deck 3 left: slopes from z 395 at Y 990 to z 165 at Y 450
    p0, p1 = (410.0, 172.0), (990.0, 395.0)
    pts = [(p0[0], p0[1] - 4), (p1[0], p1[1] - 4), (p1[0], p1[1]), (p0[0], p0[1])]
    poly = cq.Workplane("YZ").polyline(pts).close().extrude(380).translate((-110, 0, 0))
    add("static", "chute", poly)
    wall = cq.Workplane("YZ").polyline([(410, 172), (990, 395), (990, 545), (410, 322)]).close().extrude(5).translate((-115, 0, 0))
    add("static", "chute", wall)
    # tray
    add("static", "tray", box(-115, 600, 40, 410, TRAY_Z - 5, TRAY_Z))
    add("static", "tray", box(-115, 600, 35, 40, TRAY_Z - 5, TRAY_Z + 40))
    add("static", "tray", box(-115, 600, 410, 415, TRAY_Z - 5, TRAY_Z + 15))
    for x0 in (-120, 600):
        add("static", "tray", box(x0, x0 + 5, 35, 415, TRAY_Z - 5, TRAY_Z + 40))
    # counting sensor above the tray front
    add("static", "sensor", box(560, 600, 20, 35, TRAY_Z + 60, TRAY_Z + 90))
    add("static", "sensor", box(-120, -80, 20, 35, TRAY_Z + 60, TRAY_Z + 90))


def frame():
    xs, ys = (-140, 1005), (-140, 1090)
    for x in xs:
        for y in ys:
            add("frame", "frame", box(x, x + 20, y, y + 20, 0, 960))
    for z in (0, DECK[2] - 24, 940):
        add("frame", "frame", box(xs[0], xs[1] + 20, ys[0], ys[0] + 20, z, z + 20))
        add("frame", "frame", box(xs[0], xs[1] + 20, ys[1], ys[1] + 20, z, z + 20))
        add("frame", "frame", box(xs[0], xs[0] + 20, ys[0], ys[1] + 20, z, z + 20))
        add("frame", "frame", box(xs[1], xs[1] + 20, ys[0], ys[1] + 20, z, z + 20))
    # control box with two-hand start, mode buttons, emergency stop
    add("frame", "box", box(840, 1000, -138, -60, 860, 920))
    for x, color in ((865, "green"), (975, "green"), (905, "yellow"), (920, "yellow"), (935, "yellow")):
        add("frame", color, cyl((x, -100, 920), (x, -100, 930), 8))
    add("frame", "red", cyl((950, -80, 920), (950, -80, 934), 10))


def build():
    parts.clear()
    frame()
    decks()
    fences()
    chute_and_tray()
    for level in LEVELS:
        chain_loop(level)
        bar(level)
    clamp(1, "clamp1", DECK[2])
    clamp(2, "clamp2", DECK[3])
    clamp(3, "clamp3", DECK[4])
    clamp(4, "clamp4", EXIT_Z)
    return parts


if __name__ == "__main__":
    build()
    print(len(parts))
