import numpy as np
import trimesh

CLEAR = {"#cfe8ff"}


def hex_rgba(color, alpha=255):
    color = color.lstrip("#")
    return [int(color[i:i + 2], 16) for i in (0, 2, 4)] + [alpha]


def mesh_of(shape, tolerance=0.6):
    if hasattr(shape, "val"):
        shape = shape.val()
    vertices, faces = shape.tessellate(tolerance, 0.4)
    if not faces:
        return None
    points = np.array([(v.x, v.z, -v.y) for v in vertices], dtype=np.float32)
    return trimesh.Trimesh(points, np.array(faces, dtype=np.int64), process=False)


def export(parts, path, tolerance=0.6):
    """parts: iterable of (body, color, shape); Z-up mm in, Y-up mm out, one node per body."""
    groups = {}
    for body, color, shape in parts:
        mesh = mesh_of(shape, tolerance)
        if mesh is None:
            continue
        groups.setdefault(body, {}).setdefault(color, []).append(mesh)
    scene = trimesh.Scene()
    for body, colors in groups.items():
        scene.graph.update(frame_to=body, frame_from=scene.graph.base_frame)
        for index, (color, meshes) in enumerate(colors.items()):
            merged = trimesh.util.concatenate(meshes)
            alpha = 70 if color.lower() in CLEAR else 255
            material = trimesh.visual.material.PBRMaterial(baseColorFactor=hex_rgba(color, alpha), metallicFactor=0.1, roughnessFactor=0.7, doubleSided=True, alphaMode="BLEND" if alpha < 255 else "OPAQUE")
            merged.visual = trimesh.visual.TextureVisuals(material=material)
            scene.add_geometry(merged, node_name=f"{body}__{index}", geom_name=f"{body}__{index}", parent_node_name=body)
    scene.export(path)
