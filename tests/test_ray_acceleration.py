import numpy as np
import pytest
import trimesh
from backend.app.ray_acceleration import AVAILABLE,RayBVH,intersector

pytestmark=pytest.mark.skipif(not AVAILABLE,reason="Optional Numba acceleration not installed")


def test_closest_hits_match_reference_on_random_directions():
    mesh=trimesh.creation.icosphere(subdivisions=2)
    rng=np.random.default_rng(812)
    origins=rng.normal(size=(400,3)); origins*=3/np.linalg.norm(origins,axis=1,keepdims=True)
    directions=-origins+rng.normal(scale=.6,size=(400,3))
    directions/=np.linalg.norm(directions,axis=1,keepdims=True)
    assert np.array_equal(RayBVH(mesh.triangles).intersects_first(origins,directions),mesh.ray.intersects_first(origins,directions))


def test_parallel_and_inside_rays_have_correct_first_hit():
    mesh=trimesh.creation.box()
    origins=np.array([[0,0,-3],[3,0,0],[3,3,0],[0,0,0]])
    directions=np.array([[0,0,1],[-1,0,0],[0,0,1],[0,1,0]])
    expected=mesh.ray.intersects_first(origins,directions)
    actual=RayBVH(mesh.triangles).intersects_first(origins,directions)
    # Rays on shared quad diagonals can select either of two coincident faces;
    # their hit distance/plane, including misses, must remain identical.
    assert np.array_equal(actual>=0,expected>=0)
    for a,b in zip(actual,expected):
        if a>=0: assert np.allclose(mesh.face_normals[a],mesh.face_normals[b])


def test_geometry_change_invalidates_acceleration_tree():
    mesh=trimesh.creation.box()
    first=intersector(mesh)
    mesh.apply_translation([1,0,0])
    assert intersector(mesh) is not first
