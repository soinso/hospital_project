import sys
from pathlib import Path

import glb
import model

out = Path(sys.argv[1])
parts = [(node, model.COLORS[color], shape) for node, color, shape in model.build()]
glb.export(parts, out)
print(out, out.stat().st_size)
