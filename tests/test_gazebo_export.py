import hashlib
import io
import json
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import trimesh

from backend.app.gazebo_export import write_gazebo_export


def test_cutaway_changes_only_visuals_and_preserves_scene_transforms(tmp_path):
    scene = trimesh.Scene()
    for name in ['wall.front.panel', 'wall.back.panel', 'chair.seat']:
        transform = trimesh.transformations.translation_matrix([2, 3, 4])
        scene.add_geometry(trimesh.creation.box(), node_name=name, transform=transform)
    scene.export(tmp_path / 'model.glb')
    (tmp_path / 'mesh.obj').write_text(trimesh.creation.box().export(file_type='obj'))
    (tmp_path / 'room-layout.json').write_text(json.dumps({'hidden_geometry_prefixes':['wall.front']}))
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        summary = write_gazebo_export(archive, tmp_path, 2)
    with zipfile.ZipFile(buffer) as archive:
        cutaway = ET.fromstring(archive.read('world.sdf'))
        full = ET.fromstring(archive.read('world-full.sdf'))
        assert len(cutaway.findall('.//visual')) == 2
        assert len(full.findall('.//visual')) == 3
        assert ET.tostring(cutaway.find('.//collision')) == ET.tostring(full.find('.//collision'))
        assert cutaway.find('.//collision//uri').text == 'mesh.obj'
        assert full.find('.//visual//scale').text == '2 2 2'
        assert cutaway.find('.//scene/ambient') is not None
        assert cutaway.find('.//light') is not None
        assert cutaway.find('.//include_gui_default_plugins').text == 'false'
        assert len(cutaway.findall('.//plugin[@filename="MinimalScene"]')) == 1
        assert 'bullet-featherstone' in cutaway.find('.//plugin/engine/filename').text
        for name in archive.namelist():
            if name.endswith('.stl'):
                mesh = trimesh.load(io.BytesIO(archive.read(name)), file_type='stl', force='mesh')
                np.testing.assert_allclose(mesh.centroid, [2,3,4])
        assert np.isfinite(np.fromstring(summary['camera_pose'], sep=' ')).all()
    assert before == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}


def test_unstructured_export_never_guesses_a_cutaway(tmp_path):
    (tmp_path / 'mesh.obj').write_text(trimesh.creation.box().export(file_type='obj'))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        result = write_gazebo_export(archive, tmp_path, 1)
    assert result['parts'] == 1
    assert result['cutaway_hidden_visuals'] == []
    with zipfile.ZipFile(buffer) as archive:
        assert archive.read('world.sdf') == archive.read('world-full.sdf')


@pytest.mark.parametrize('scale', [0, -1, float('nan'), float('inf')])
def test_invalid_scale_is_rejected(tmp_path, scale):
    with zipfile.ZipFile(io.BytesIO(), 'w') as archive:
        with pytest.raises(ValueError):
            write_gazebo_export(archive, tmp_path, scale)
