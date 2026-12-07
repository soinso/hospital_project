import json
import sys
from pathlib import Path

WZ_DIR = Path(sys.argv[1])
OUT = Path(sys.argv[2])
sys.path.insert(0, str(WZ_DIR))
sys.path.insert(0, str(Path(__file__).parent))

import glb  # noqa: E402
import model  # noqa: E402
from animate import FPS, LZ, PLANS, STEP, Fold, bar_tip, drop, ease, frames, rect_after  # noqa: E402
from render import color  # noqa: E402

HIDDEN = ()


def hex_of(rgb):
    return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)


def rig():
    arms = {}
    for level, spec in model.LEVELS.items():
        pivot, pivot_z = spec["pivot"]
        if spec["axis"] == "x":
            arms[f"arm{level}"] = dict(origin=[pivot, 0.0, pivot_z], direction=[0, 1, 0], sign=-1)
        else:
            arms[f"arm{level}"] = dict(origin=[0.0, pivot, pivot_z], direction=[1, 0, 0], sign=1)
    return arms


def export_model():
    parts = [("frame", hex_of(color(p["name"])), p["shape"]) for p in model.parts]
    for level in model.LEVELS:
        moving, _ = model.arm_parts(level, model.PARK_ANGLE)
        parts += [(f"arm{level}", hex_of(color(name)), shape) for name, shape, _ in moving]
    parts += [("spacer", "#d9268c", shape) for _, shape in model.towel_stops()]
    glb.export(parts, OUT / "white_zone.glb")


def strip(axis, section, v0, v1):
    flat = [round(value, 1) for point in section for value in point]
    return [axis, round(v0, 1), round(v1, 1), flat]


def flat_strip(rect, z):
    (x0, x1), (y0, y1) = rect
    return strip("x", [(x0, z), (x1, z)], y0, y1)


class Track:
    def __init__(self):
        self.frames = []
        self.captions = []
        self.angles = {level: model.PARK_ANGLE for level in model.LEVELS}
        self.spacer = 0.0

    def caption(self, text):
        if not self.captions or self.captions[-1] != text:
            self.captions.append(text)
        return len(self.captions) - 1

    def add(self, cloth, text):
        deltas = [round(self.angles[level] - model.PARK_ANGLE, 2) for level in model.LEVELS]
        self.frames.append(dict(a=deltas, s=round(self.spacer, 1), c=[cloth], t=self.caption(text)))


def track_for(kind):
    plan = PLANS[kind]
    track = Track()
    rect = plan["start"]
    lift = 2.5
    first = "โหมดผ้าเช็ดมือ  ขอบกั้นชั้น 2 เลื่อนออก 82.5 มม." if plan["spacer"] else "วางผ้าให้ตรงสติกเกอร์  แล้วกดปุ่มเริ่มพร้อมกันสองมือ"
    count = frames(2.2)
    for i in range(count):
        t = i / (count - 1)
        track.spacer = -model.SPACER * (1 - ease(t * 1.4)) if plan["spacer"] else 0.0
        track.add(flat_strip(rect, LZ[1] + lift + 120 * (1 - ease(t * 1.6))), first)
    for level, out_to, text in plan["folds"]:
        spec = model.LEVELS[level]
        across, along_range = (rect[0], rect[1]) if spec["axis"] == "x" else (rect[1], rect[0])
        fold = Fold(level, across, along_range, out_to)
        end = model.END_ANGLE[level]
        for phase in ("push", "pull", "slide"):
            count = frames(STEP[phase])
            for i in range(count):
                t = i / (count - 1)
                if phase == "push":
                    angle = model.PARK_ANGLE + (end - model.PARK_ANGLE) * ease(t)
                elif phase == "pull":
                    angle = end + (model.PARK_ANGLE - end) * ease(t)
                else:
                    angle = model.PARK_ANGLE
                track.angles[level] = angle
                section = fold.section(phase, t, bar_tip(level, angle))
                track.add(strip(fold.axis, section, *fold.v), text)
        if out_to == "exit":
            last = fold.section("slide", 1.0, None)
            count = frames(0.5)
            for i in range(count):
                track.add(strip(fold.axis, drop(last, fold.rest, i / (count - 1)), *fold.v), text)
            break
        rect = rect_after(level, rect, out_to)
        for _ in range(frames(STEP["rest"])):
            track.add(flat_strip(rect, LZ[level + 1] + lift), text)
    last = track.frames[-1]["c"][0]
    for _ in range(frames(1.6)):
        track.add(last, "ผ้าที่พับเสร็จลงถาดรับกอง  Sensor นับ  ครบ 10 ชิ้นมีเสียงเตือน")
    return dict(title=plan["title"], frames=track.frames, captions=track.captions)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    export_model()
    data = dict(
        fps=FPS,
        speed=1.0,
        order=["arm1", "arm2", "arm3", "arm4"],
        rig=dict(arms=rig(), spacer=dict(direction=[1, 0, 0])),
        cloths={"diaper": "#ffd140", "pillow": "#4d99ff", "towel": "#ff734d"},
        tracks={kind: track_for(kind) for kind in ("diaper", "pillow", "towel")},
    )
    (OUT / "white_zone_anim.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
