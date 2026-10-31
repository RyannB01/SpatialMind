import json

import numpy as np
import trimesh

from backend.app.materials import Camera,mesh_fingerprint
from backend.app.orientation import correct_upright
from backend.app.reconstruction import _spatial_frame_from_camera_path
from backend.app.storage import write_json
from backend.app.scene_services import inspect_model_quality


def test_surface_with_supporting_points_is_not_reported_as_points_only(tmp_path):
    scene=trimesh.Scene()
    mesh=trimesh.creation.icosphere(subdivisions=2)
    scene.add_geometry(mesh)
    scene.add_geometry(trimesh.points.PointCloud(mesh.vertices))
    scene.export(tmp_path/'mixed.glb')
    quality=inspect_model_quality(tmp_path/'mixed.glb')
    assert quality['faces']==len(mesh.faces)
    assert quality['status']!='point-cloud'


def test_camera_up_resolves_ambiguous_path_normal_sign():
    centers=np.array([[-1,0,-1],[1,0,-1],[1,0,1],[-1,0,1]],float)
    centers=np.vstack([centers,centers])
    cloud=trimesh.points.PointCloud([[-2,-3,-2],[2,-3,2],[-2,1,2],[2,1,-2]])
    frame,transform=_spatial_frame_from_camera_path(centers,cloud,np.tile([0,1,0],(8,1)))
    assert frame["camera_up_alignment"]>.99
    assert (transform[:3,:3]@np.array([0,1,0]))[1]>.99
    assert np.linalg.det(transform[:3,:3])>.99


def test_saved_flip_preserves_face_labels_and_original_geometry(tmp_path,monkeypatch):
    mesh=trimesh.creation.box();mesh.apply_translation([0,-1,0]);mesh.export(tmp_path/'mesh.ply')
    mesh=trimesh.load(tmp_path/'mesh.ply',force='mesh',process=False)
    trimesh.points.PointCloud(mesh.vertices).export(tmp_path/'point-cloud.ply')
    mesh.export(tmp_path/'model.glb')
    transform=np.diag([1.,-1.,-1.,1.])
    write_json(tmp_path/'reconstruction.json',{'spatial_frame':{'source_to_world':transform.tolist()}})
    old_hash=mesh_fingerprint(mesh)
    artifact=tmp_path/'material-versions/old';artifact.mkdir(parents=True)
    labels=np.full(12,4,np.uint8);np.savez_compressed(artifact/'faces.npz',labels=labels)
    manifest={'artifact_dir':'material-versions/old','mesh_sha256':old_hash}
    write_json(tmp_path/'materials/manifest.json',manifest)
    cameras=[Camera('a',64,64,np.eye(3),np.diag([1.,-1.,-1.]),np.zeros(3))]
    monkeypatch.setattr('backend.app.orientation.registered_views',lambda *a:(cameras,transform,tmp_path))
    monkeypatch.setattr('backend.app.orientation.analyze_layout',lambda *a:None)
    result=correct_upright(tmp_path,tmp_path)
    assert result['changed'] and result['camera_up_alignment']==1.
    new_mesh=trimesh.load(tmp_path/'mesh.ply',force='mesh',process=False)
    np.testing.assert_array_equal(new_mesh.faces,mesh.faces)
    updated=json.loads((tmp_path/'materials/manifest.json').read_text())
    assert updated['mesh_sha256']==mesh_fingerprint(new_mesh) != old_hash
    np.testing.assert_array_equal(np.load(tmp_path/updated['artifact_dir']/'faces.npz')['labels'],labels)
    original=next((tmp_path/'geometry-versions').iterdir())
    assert mesh_fingerprint(trimesh.load(original/'mesh.ply',force='mesh',process=False))==old_hash
