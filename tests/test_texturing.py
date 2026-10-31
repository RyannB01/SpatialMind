import json
import struct
import numpy as np
import pytest
import trimesh
from PIL import Image
from backend.app.materials import Camera
from backend.app.texturing import camera_triangles,choose_views,make_atlas


def camera():
    return Camera("test",64,64,np.array([[30,0,32],[0,30,32],[0,0,1.]]),np.eye(3),np.array([0,0,5.]))


def test_texture_selection_excludes_occluded_faces():
    mesh=trimesh.creation.box()
    selected=choose_views(mesh,[camera()],np.eye(4),lambda *_:None)
    assert (selected>=0).sum()==2
    assert np.all(mesh.triangles_center[selected>=0,2]<0)


def test_atlas_preserves_face_geometry_and_embeds_image(tmp_path):
    mesh=trimesh.creation.box()
    selected=choose_views(mesh,[camera()],np.eye(4),lambda *_:None)
    textured,atlas=make_atlas(mesh,[camera()],[Image.new("RGB",(64,64),(220,50,10))],np.eye(4),selected)
    assert np.array_equal(textured.triangles,mesh.triangles)
    assert np.isfinite(textured.visual.uv).all()
    assert np.all((textured.visual.uv>=0)&(textured.visual.uv<=1))
    target=tmp_path / "texture.glb"
    textured.export(target)
    raw=target.read_bytes(); size=struct.unpack("<I",raw[12:16])[0]
    document=json.loads(raw[20:20+size])
    assert "TEXCOORD_0" in document["meshes"][0]["primitives"][0]["attributes"]
    assert document["images"][0]["mimeType"]=="image/png"
    assert len(trimesh.load(target).geometry["geometry_0"].faces)==len(mesh.faces)


def test_texture_uses_perspective_3d_sampling():
    mesh=trimesh.Trimesh(vertices=[[-.5,-.5,2],[.5,-.5,4],[-.5,.5,3]],faces=[[0,1,2]],process=False)
    cam=Camera("gradient",64,64,np.array([[30,0,32],[0,30,32],[0,0,1.]]),np.eye(3),np.zeros(3))
    y,x=np.mgrid[:64,:64]
    pixels=np.stack([x*3,y*3,np.zeros_like(x)],axis=-1).astype(np.uint8)
    _,atlas=make_atlas(mesh,[cam],[Image.fromarray(pixels)],np.eye(4),np.array([0]),tile_size=12)
    bary=np.array([3/7,2/7,2/7])
    point=bary@mesh.vertices
    expected=(cam.K@point)[:2]/point[2]*3
    assert np.allclose(np.asarray(atlas)[4,4,:2],expected,atol=1)


def test_no_view_uses_only_observed_color_fallback():
    mesh=trimesh.Trimesh(vertices=[[0,0,0],[1,0,0],[0,1,0]],faces=[[0,1,2]],process=False)
    mesh.visual.vertex_colors=np.tile([25,75,125,255],(3,1))
    _,atlas=make_atlas(mesh,[],[],np.eye(4),np.array([-1]))
    assert np.asarray(atlas)[4,4].tolist()==[25,75,125]
