import numpy as np

from backend.app.layout import extract_planes, supported_junctions


def test_observed_right_angle_has_supported_junction():
    rng=np.random.default_rng(3)
    grid=np.linspace(0,3,60)
    yz=np.array(np.meshgrid(grid,grid)).reshape(2,-1).T;xy=yz.copy()
    points=np.concatenate([np.column_stack([np.zeros(len(yz)),yz]),np.column_stack([xy,np.zeros(len(xy))])])
    points+=rng.normal(0,.003,points.shape)
    planes,tolerance=extract_planes(points,distance=.02)
    assert len(planes)==2
    corners=supported_junctions(planes,tolerance)
    assert len(corners)==1
    assert abs(corners[0]["angle_deg"]-90)<1
    assert np.linalg.norm(np.array(corners[0]["end"])-corners[0]["start"])>2


def test_unobserved_intersection_does_not_connect_separate_patches():
    rng=np.random.default_rng(4)
    yz=rng.uniform(1,3,(2500,2));xy=rng.uniform(1,3,(2500,2))
    points=np.concatenate([np.column_stack([np.zeros(2500),yz]),np.column_stack([xy,np.zeros(2500)])])
    planes,tolerance=extract_planes(points,distance=.02)
    assert len(planes)==2
    assert supported_junctions(planes,tolerance)==[]
