import json
import sys
from pathlib import Path

X_DIR = Path(sys.argv[1])
OUT = Path(sys.argv[2])
sys.path.insert(0, str(X_DIR))
sys.path.insert(0, str(Path(__file__).parent))

import glb  # noqa: E402
import MACHINE_X1_DIAPER as x1  # noqa: E402
import MACHINE_X2_MULTI as x2  # noqa: E402


def x2_model():
    layout = x2.layout()
    parts = x2.frame(layout) + x2.stations(layout) + x2.services(layout)
    glb.export([("frame", p.paint(), p.shape) for p in parts], OUT / "x2_multi.glb")


def x1_model():
    parts = x1.pose_parts({}, 0.0, False)
    glb.export([(p.body if p.body in ("p1", "p2", "p3", "p4", "door") else "frame", p.paint(), p.shape) for p in parts], OUT / "x1_diaper.glb")
    pivots = {key: dict(origin=list(spec["axis"]), direction=list(spec["direction"])) for key, spec in x1.PANELS.items()}
    pivots["door"] = dict(origin=[x1.DOOR_LO, 0.0, x1.DECK - 8], direction=[0, 1, 0])
    consts = dict(deck=x1.DECK, axis_z=x1.AXIS_Z, center=x1.CENTER, quarter=x1.QUARTER, half=x1.CLOTH_HALF, door=[x1.DOOR_LO, x1.DOOR_HI])
    (OUT / "x1_rig.json").write_text(json.dumps(dict(pivots=pivots, consts=consts)))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    x2_model()
    x1_model()
