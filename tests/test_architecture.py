from pathlib import Path
import json
import numpy as np
import pytest
import trimesh

from backend.app.materials import Camera, CLASSES, COLORS, fuse_votes, project_visible_faces, mesh_fingerprint
from backend.app.physics import calibrate, run_simulation
from backend.app.storage import Store, write_json
from backend.app.workflow import SimulationRequest


def test_occlusion_rejects_back_surface():
    mesh=trimesh.creation.box()
    camera=Camera("view",64,64,np.array([[50,0,32],[0,50,32],[0,0,1.]]),np.eye(3),np.array([0,0,5.]))
    ids,labels,weights=project_visible_faces(mesh,camera,np.eye(4),np.full((64,64),4,np.uint8),np.ones((64,64),np.float32))
    assert len(ids)==2
    assert np.all(mesh.triangles_center[ids,2]<0)
    assert np.all(labels==4)


def test_multi_view_conflict_and_single_view_are_unknown():
    votes=np.array([[0,0,0,0,2.,0],[0,0,0,1.,1.,0],[0,0,0,0,1.,0]])
    labels,_=fuse_votes(votes,np.array([2,2,1]))
    assert labels.tolist()==[4,0,0]


def test_calibration_is_measured_and_rejects_off_mesh():
    mesh=trimesh.creation.box()
    value=calibrate(mesh,[-.5,-.5,-.5],[.5,-.5,-.5],2)
    assert value["meters_per_unit"]==2
    with pytest.raises(ValueError):
        calibrate(mesh,[20,20,20],[21,20,20],1)


def test_durable_task_restart_reports_interruption(tmp_path):
    store=Store(tmp_path / "state.db")
    task=store.task("scan","materials")
    store.update_task(task,"scan","materials","running",{"progress":50})
    reopened=Store(tmp_path / "state.db")
    assert reopened.get_task(task)["status"]=="interrupted"


def fixture_model(tmp_path):
    mesh=trimesh.creation.box(extents=[2,2,2])
    mesh.apply_translation([0,1,0])
    mesh.export(tmp_path / "mesh.ply"); mesh.export(tmp_path / "model.glb")
    mesh=trimesh.load(tmp_path / "mesh.ply",force="mesh",process=False)
    labels=np.full(len(mesh.faces),4,dtype=np.uint8); labels[0]=0
    write_json(tmp_path / "materials" / "manifest.json",{"checkpoint":"test","revision":"fixture","mesh_sha256":mesh_fingerprint(mesh)})
    np.savez_compressed(tmp_path / "materials" / "faces.npz",labels=labels)
    write_json(tmp_path / "calibration.json",{"meters_per_unit":1,"mesh_sha256":mesh_fingerprint(mesh)})
    return mesh


@pytest.mark.parametrize("hazard",["fire","earthquake","flood"])
def test_hazards_finite_unknowns_excluded_and_progressive(tmp_path,hazard):
    fixture_model(tmp_path)
    params=SimulationRequest(hazard=hazard,duration_s=4,steps=8,heat_power_w=50000).model_dump()
    result=run_simulation(tmp_path,tmp_path / "simulations" / hazard,params,lambda *_:None)
    fields=np.load(tmp_path / "simulations" / hazard / "fields.npz")
    assert np.isfinite(fields["damage"]).all()
    assert np.all(fields["damage"][:,0]==-1)
    assert (np.diff(fields["damage"][:,1:],axis=0)>=-1e-6).all()
    assert result["unknown_faces"]==1
    if hazard=="fire":
        assert result["history"][-1]["max_temperature_c"]>20
    elif hazard=="flood":
        assert result["history"][-1]["max_water_pressure_pa"]>0
    else:
        assert max(row["max_displacement_m"] for row in result["history"])>0


def test_zero_heat_preserves_ambient(tmp_path):
    fixture_model(tmp_path)
    result=run_simulation(tmp_path,tmp_path / "zero",SimulationRequest(hazard="fire",heat_power_w=0,steps=4).model_dump(),lambda *_:None)
    assert result["history"][-1]["max_temperature_c"]==pytest.approx(20,abs=1e-6)


def test_changed_geometry_rejects_stale_labels(tmp_path):
    fixture_model(tmp_path)
    calibration=json.loads((tmp_path / "calibration.json").read_text()); calibration["mesh_sha256"]="stale"
    write_json(tmp_path / "calibration.json",calibration)
    with pytest.raises(ValueError,match="Mesh changed"):
        run_simulation(tmp_path,tmp_path / "stale",SimulationRequest(hazard="flood").model_dump(),lambda *_:None)
