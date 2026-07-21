"""Headless Blender conversion invoked only when BLENDER_EXECUTABLE is configured."""
from __future__ import annotations

import argparse
import bpy


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    bpy.ops.wm.ply_import(filepath=args.input)
    for item in bpy.context.selected_objects:
        if item.type == "MESH":
            modifier = item.modifiers.new("SpatialMind weighted normals", "WEIGHTED_NORMAL")
            bpy.context.view_layer.objects.active = item
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.ops.export_scene.gltf(filepath=args.output, export_format="GLB", export_yup=True, export_materials="EXPORT")


if __name__ == "__main__":
    main()
