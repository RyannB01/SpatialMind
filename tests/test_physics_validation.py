"""Analytic and conservation checks for the reduced solver's stated equations."""
import json
import numpy as np
import pytest
import trimesh
from tests.test_architecture import fixture_model
from backend.app.physics import run_simulation, _network
from backend.app.workflow import SimulationRequest


def test_hydrostatic_pressure_matches_rho_g_h(tmp_path):
    mesh=fixture_model(tmp_path)
    request=SimulationRequest(hazard="flood",water_level_m=2,steps=4,duration_s=4).model_dump()
    run_simulation(tmp_path,tmp_path / "flood",request,lambda *_:None)
    fields=np.load(tmp_path / "flood/fields.npz")
    expected=1000*9.80665*np.maximum(2-mesh.triangles_center[:,1],0)
    assert np.allclose(fields["water_pressure_pa"],expected)


def test_zero_ground_acceleration_has_no_response(tmp_path):
    fixture_model(tmp_path)
    request=SimulationRequest(hazard="earthquake",acceleration_g=0,steps=4,duration_s=4).model_dump()
    result=run_simulation(tmp_path,tmp_path / "quake",request,lambda *_:None)
    assert all(row["max_displacement_m"]==0 for row in result["history"])
    assert all(row["max_stress_pa"]==0 for row in result["history"])


def test_heat_energy_is_bounded_by_total_supplied_power(tmp_path):
    mesh=fixture_model(tmp_path); mesh.merge_vertices()
    request=SimulationRequest(hazard="fire",heat_power_w=10000,steps=20,duration_s=10).model_dump()
    run_simulation(tmp_path,tmp_path / "heat",request,lambda *_:None)
    labels=np.load(tmp_path / "materials/faces.npz")["labels"]
    _,_,_,capacity,_,_=_network(mesh,labels,request["thickness_m"],{})
    temperature=np.load(tmp_path / "heat/fields.npz")["temperature_c"]
    energy=float(np.sum(capacity*(temperature-20)))
    # Implicit thermal diffusion conserves internal transfer; ambient cooling
    # removes energy, so the stored energy cannot exceed source power × time.
    assert 0<energy<=request["heat_power_w"]*request["duration_s"]*(1+1e-6)


def test_queued_scenario_uses_scale_snapshot(tmp_path):
    fixture_model(tmp_path)
    calibration=json.loads((tmp_path / "calibration.json").read_text())
    updated={**calibration,"meters_per_unit":3}
    (tmp_path / "calibration.json").write_text(json.dumps(updated))
    result=run_simulation(tmp_path,tmp_path / "snapshot",SimulationRequest(hazard="flood",steps=4).model_dump(),lambda *_:None,calibration_snapshot=calibration)
    assert result["calibration"]["meters_per_unit"]==1
