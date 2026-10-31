"""Portable, lit static Gazebo worlds; presentation never removes collisions."""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import trimesh


def element(parent, tag, value=None, **attributes):
    child = ET.SubElement(parent, tag, attributes)
    if value is not None:
        child.text = str(value)
    return child


def xml(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def write_gazebo_export(archive, folder: Path, scale: float):
    """Write all assets relative to the archive root, using existing node names."""
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("Gazebo export scale must be finite and positive")
    layout_path = folder / "room-layout.json"
    layout = json.loads(layout_path.read_text()) if layout_path.exists() else {}
    hidden = tuple(p for p in layout.get("hidden_geometry_prefixes", []) if isinstance(p, str) and p)
    parts = []
    if layout and (folder / "model.glb").exists():
        scene = trimesh.load(folder / "model.glb", force="scene", process=False)
        for node in sorted(scene.graph.nodes_geometry):
            transform, geometry = scene.graph[node]
            mesh = scene.geometry[geometry]
            if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
                continue  # Raw context points are not completed room solids.
            mesh = mesh.copy()
            mesh.apply_transform(transform)
            parts.append((str(node), mesh))
    if not parts:
        parts = [("scan", trimesh.load(folder / "mesh.obj", force="mesh", process=False))]

    model = ET.Element("model", name="spatialmind")
    element(model, "static", "true")
    link = element(model, "link", name="scan")
    element(link, "pose", "0 0 0 1.570796326795 0 0")

    def geometry(parent, uri):
        mesh = element(element(parent, "geometry"), "mesh")
        element(mesh, "uri", uri)
        element(mesh, "scale", f"{scale} {scale} {scale}")

    hidden_visuals = []
    bounds = []
    for index, (name, mesh) in enumerate(parts):
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
        uri = f"gazebo/meshes/{index:04d}-{safe}.stl"
        archive.writestr(uri, trimesh.exchange.stl.export_stl(mesh))
        visual = element(link, "visual", name=f"part_{index}_{safe}")
        geometry(visual, uri)
        material = element(visual, "material")
        element(material, "ambient", "0.60 0.60 0.60 1")
        element(material, "diffuse", "0.72 0.72 0.72 1")
        element(material, "specular", "0.06 0.06 0.06 1")
        if hidden and name.startswith(hidden):
            hidden_visuals.append(visual.get("name"))
        points = np.asarray(mesh.bounds) * scale
        bounds.extend([[p[0], -p[2], p[1]] for p in points])
    # Collisions always use the original complete mesh, including cutaway walls.
    geometry(element(link, "collision", name="complete_room"), "mesh.obj")
    asset = ET.Element("sdf", version="1.9")
    asset.append(copy.deepcopy(model))
    archive.writestr("model.sdf", xml(asset))

    points = np.asarray(bounds)
    lower, upper = points.min(0), points.max(0)
    center = (lower + upper) * .5
    span = max(float(np.max(upper - lower)), .5)
    camera = center + span * np.array([.75, -1.05, .65])
    delta = center - camera
    yaw = math.atan2(delta[1], delta[0])
    pitch = math.atan2(-delta[2], np.linalg.norm(delta[:2]))
    camera_pose = " ".join(str(float(v)) for v in [*camera, 0, pitch, yaw])

    def world(cutaway):
        root = ET.Element("sdf", version="1.9", attrib={"xmlns:gz": "https://gazebosim.org/schemas"})
        w = element(root, "world", name="spatialmind_room")
        physics = element(w, "physics", name="reference", type="ignored")
        element(physics, "max_step_size", .001)
        element(physics, "real_time_factor", 1)
        for filename, name in [("physics", "Physics"), ("user-commands", "UserCommands"), ("scene-broadcaster", "SceneBroadcaster")]:
            plugin = element(w, "plugin", filename=f"gz-sim-{filename}-system", name=f"gz::sim::systems::{name}")
            if name == "Physics":
                element(element(plugin, "engine"), "filename", "gz-physics-bullet-featherstone-plugin")
        scene = element(w, "scene")
        element(scene, "ambient", "0.45 0.45 0.45 1")
        element(scene, "background", "0.18 0.19 0.21 1")
        light = element(w, "light", name="room_light", type="directional")
        element(light, "pose", "0 0 10 0 0 0")
        element(light, "diffuse", "0.8 0.8 0.8 1")
        element(light, "specular", "0.1 0.1 0.1 1")
        element(light, "direction", "-0.4 0.6 -1")
        element(light, "cast_shadows", "true")
        element(element(w, "gz:policies"), "include_gui_default_plugins", "false")
        gui = element(w, "gui", fullscreen="0")
        for filename in ["MinimalScene", "GzSceneManager", "InteractiveViewControl", "CameraTracking", "EntityContextMenuPlugin", "WorldControl", "WorldStats", "EntityTree", "Screenshot"]:
            plugin = element(gui, "plugin", filename=filename, name="3D View" if filename == "MinimalScene" else filename)
            config = element(plugin, "gz-gui")
            element(config, "title", "3D View" if filename == "MinimalScene" else filename)
            element(config, "property", "false", key="showTitleBar", type="bool")
            docked = filename in {"MinimalScene", "EntityTree"}
            element(config, "property", "docked" if docked else "floating", key="state", type="string")
            if filename == "MinimalScene":
                element(plugin, "engine", "ogre")
                element(plugin, "scene", "scene")
                element(plugin, "ambient_light", "0.45 0.45 0.45")
                element(plugin, "background_color", "0.18 0.19 0.21")
                element(plugin, "camera_pose", camera_pose)
            elif filename in {"WorldControl", "WorldStats", "Screenshot"}:
                element(config, "property", 150 if filename != "Screenshot" else 50, key="width", type="double")
                element(config, "property", 70, key="height", type="double")
                element(config, "property", 10 if filename != "WorldStats" else 180, key="x", type="double")
                element(config, "property", 10 if filename == "Screenshot" else 85, key="y", type="double")
                if filename == "WorldControl":
                    element(plugin, "play_pause", "true")
                    element(plugin, "step", "true")
                    element(plugin, "start_paused", "true")
                    element(plugin, "service", "/world/spatialmind_room/control")
                if filename == "WorldStats":
                    element(plugin, "topic", "/world/spatialmind_room/stats")
            elif not docked:
                element(config, "property", 5, key="width", type="double")
                element(config, "property", 5, key="height", type="double")
        room = copy.deepcopy(model)
        if cutaway:
            room_link = room.find("link")
            for visual in list(room_link.findall("visual")):
                if visual.get("name") in hidden_visuals:
                    room_link.remove(visual)
        w.append(room)
        return xml(root)

    archive.writestr("world.sdf", world(True))
    archive.writestr("world-full.sdf", world(False))
    summary = {"schema": "spatialmind-gazebo/v2", "parts": len(parts), "cutaway_hidden_visuals": hidden_visuals,
               "collision_geometry": "complete original mesh.obj", "static": True,
               "camera_pose": camera_pose, "scale": scale,
               "limitation": "Static geometry only; no exported hazard solver or independent object motion."}
    archive.writestr("gazebo/manifest.json", json.dumps(summary, indent=2))
    archive.writestr("gazebo/README.txt", "Open ../world.sdf for a lit interior cutaway; ../world-full.sdf shows every wall.\nKeep the extracted folder together. Collisions remain complete in both worlds.\nThe model is static: disaster simulations and movable objects are not exported.\n")
    return summary
