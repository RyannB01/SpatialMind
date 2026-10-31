"""Phased material/simulation API. Heavy tasks share one bounded PC worker."""
from __future__ import annotations

import json
import os
import zipfile
import hashlib
import io
from pathlib import Path
from typing import Literal

import numpy as np
import trimesh
from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from .materials import CHECKPOINT, REVISION, label_model
from .physics import FIELDS, calibrate, material_catalog, run_simulation, scenario_key
from .storage import Store, write_json
from .capture import ingest_rgbd
from .texturing import texture_model
from .objects import label_objects
from .layout import analyze_layout
from .room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
from .solid_domain import proxy_domain,save_domain
from .fire_materials import object_material_assignments
from .object_identity import present_layout
from .gazebo_export import write_gazebo_export
from .instance_geometry import geometry_check
from .solid_fem import run_solid_fem,VERSION as FEM_VERSION
from .object_dynamics import prepare_scene,run_objects,VERSION as OBJECT_VERSION


def build_automatic_version(root,store,model_directory,model_id,progress,*,repair_geometry=False):
    """Publish only a completed child; preserve source geometry and project membership."""
    from uuid import uuid4
    from .auto_structure import generate_structure
    source=model_directory(model_id)
    previous=None
    if (source/'room-layout.json').exists():
        previous=source
        model_id=json.loads((source/'room-layout.json').read_text())['source_model']
        source=model_directory(model_id)
    # A retry from an older browser tab must still respect the latest published
    # confirmations for this capture, rather than restarting their identities.
    latest=json.loads((source/'reconstruction.json').read_text()).get('structural_model_id')
    if latest:
        candidate=model_directory(latest)
        if (candidate/'automatic-structure.json').is_file():previous=candidate
    child_id=str(uuid4());child=model_directory(child_id)
    staging=root/'data/structure-staging'/child_id
    with store.connect() as db:
        parent=db.execute('SELECT project_id FROM models WHERE id=?',(model_id,)).fetchone()
        project=parent[0] if parent else 'local'
        db.execute('INSERT INTO models VALUES (?,?,?)',(child_id,project,json.dumps({'source_model':model_id,'kind':'automatic-structure'})))
    result=generate_structure(source,root/'backend/runs'/model_id,staging,progress,
                checkpoint=Path(os.getenv('SPATIALMIND_OBJECT_MODEL',str(root/'backend/checkpoints/yolo11s-seg.pt'))),
                material_cache=root/'backend/checkpoints',previous=previous,repair_geometry=repair_geometry)
    if child.exists():raise FileExistsError('Structural version already exists')
    staging.rename(child)
    store.version(child_id,'automatic-structure',result)
    metadata=json.loads((source/'reconstruction.json').read_text())
    metadata['structural_model_id']=child_id
    metadata.pop('structural_model_error',None)
    write_json(source/'reconstruction.json',metadata)
    return result


class CalibrationRequest(BaseModel):
    first: list[float] = Field(min_length=3,max_length=3)
    second: list[float] = Field(min_length=3,max_length=3)
    distance_m: float = Field(gt=0,le=10000,allow_inf_nan=False)


class AutomaticStructureRequest(BaseModel):
    repair_geometry: bool = False


class MaterialsRequest(BaseModel):
    threshold: float = Field(default=.6,ge=.4,le=.99,allow_inf_nan=False)
    min_views: int = Field(default=2,ge=2,le=8)
    max_views: int = Field(default=12,ge=2,le=42)


class SimulationRequest(BaseModel):
    solver: Literal["surface-network","solid-fem","rigid-objects"] = "surface-network"
    hazard: Literal["fire","earthquake","flood"]
    duration_s: float = Field(default=20,gt=0,le=600,allow_inf_nan=False)
    steps: int = Field(default=40,ge=2,le=120)
    record_playback: bool = False
    thickness_m: float = Field(default=.1,gt=0,le=2,allow_inf_nan=False)
    support_band_m: float = Field(default=.05,gt=0,le=2,allow_inf_nan=False)
    damping_ratio: float = Field(default=.1,ge=0,le=1,allow_inf_nan=False)
    acceleration_g: float = Field(default=.3,ge=0,le=3,allow_inf_nan=False)
    earthquake_input: Literal["acceleration","magnitude"] = "acceleration"
    magnitude: float = Field(default=6.5,ge=3,le=9,allow_inf_nan=False)
    frequency_hz: float = Field(default=1.5,gt=0,le=10,allow_inf_nan=False)
    earthquake_motion_duration_s: float | None = Field(default=None,gt=0,le=3600,allow_inf_nan=False)
    water_level_m: float = Field(default=1,ge=0,le=20,allow_inf_nan=False)
    flood_outside_level_m: float = Field(default=0,ge=0,le=20,allow_inf_nan=False)
    flood_flow_speed_m_s: float = Field(default=0,ge=0,le=10,allow_inf_nan=False)
    flood_flow_direction_deg: float = Field(default=0,ge=-180,le=180,allow_inf_nan=False)
    flood_wet_strength: bool = True
    flood_wetting_time_s: float = Field(default=600,ge=30,le=86400,allow_inf_nan=False)
    water_reference_y_m: float | None = Field(default=None,ge=-10000,le=10000,allow_inf_nan=False)
    heat_power_w: float = Field(default=500,ge=0,le=1e6,allow_inf_nan=False)
    source_radius_m: float = Field(default=1,gt=0,le=20,allow_inf_nan=False)
    source_position: list[float] = Field(default=[0,0,0],min_length=3,max_length=3)
    material_overrides: dict[str,dict[str,float]] = Field(default_factory=dict)
    poisson_ratio: float = Field(default=.25,ge=-.49,le=.49,allow_inf_nan=False)
    heat_loss_rate_s: float = Field(default=.02,ge=0,le=1,allow_inf_nan=False)
    thermal_expansion_1_k: float = Field(default=1e-5,ge=0,le=.001,allow_inf_nan=False)
    object_friction: float = Field(default=.4,ge=0,le=2,allow_inf_nan=False)
    fire_mode: Literal["heating","material-fire"] = "heating"
    fire_source: Literal["point","floor"] = "point"
    fire_ventilation_limit_w: float = Field(default=300000,ge=0,le=3000000,allow_inf_nan=False)
    fire_restraint_ratio: float = Field(default=.1,ge=0,le=1,allow_inf_nan=False)
    fire_cold_utilization: float = Field(default=.25,gt=0,le=.95,allow_inf_nan=False)
    enable_breakage: bool = True
    wall_cracking: bool = True
    wall_failure: bool = True
    wall_debris_span_m: float = Field(default=.85,ge=.25,le=4,allow_inf_nan=False)
    wall_tensile_strength_pa: float = Field(default=500000,gt=0,le=1e9,allow_inf_nan=False)
    wall_story_period_s: float = Field(default=.1,ge=.03,le=3,allow_inf_nan=False)
    object_overrides: dict[str,dict[str,float]] = Field(default_factory=dict,max_length=64)

    @model_validator(mode="after")
    def reference_magnitude(self):
        # Explicit teaching presets, not a ground-motion prediction equation.
        if self.hazard == "earthquake" and self.earthquake_input == "magnitude":
            self.acceleration_g = float(np.exp(np.interp(self.magnitude,[3,4,5,6,7,8,9],np.log([.01,.03,.1,.3,.6,1,1.5]))))
        return self


class TextureRequest(BaseModel):
    max_views: int = Field(default=12,ge=1,le=42)
    tile_size: int = Field(default=12,ge=8,le=16)


class ObjectsRequest(BaseModel):
    threshold: float = Field(default=.5,ge=.4,le=.95,allow_inf_nan=False)
    max_views: int = Field(default=24,ge=2,le=42)


class RoomProxyRequest(BaseModel):
    width_m: float = Field(default=DEFAULT_DIMENSIONS["width_m"],ge=2,le=12,allow_inf_nan=False)
    length_m: float = Field(default=DEFAULT_DIMENSIONS["length_m"],ge=2.8,le=12,allow_inf_nan=False)
    height_m: float = Field(default=DEFAULT_DIMENSIONS["height_m"],ge=2.2,le=6,allow_inf_nan=False)
    entity_offsets: dict[str,list[float]] = Field(default_factory=dict,max_length=24)


class SolidRequest(BaseModel):
    cell_size_m: float = Field(default=.4,ge=.1,le=1,allow_inf_nan=False)


def create_workflow(root: Path, executor, model_directory):
    router=APIRouter(prefix="/workflow")
    store=Store(root / "backend" / "state" / "spatialmind.sqlite3")

    def directory(model_id):
        folder=model_directory(model_id)
        if not (folder / "model.glb").exists():
            raise HTTPException(404,"Saved model not found")
        return folder

    def submit(model_id,kind,fn):
        task_id=store.task(model_id,kind)
        def run():
            def progress(value,message):
                store.update_task(task_id,model_id,kind,"running",{"progress":value,"message":message})
            try:
                progress(1,"Starting task")
                result=fn(progress)
                store.version(model_id,kind,result)
                store.update_task(task_id,model_id,kind,"complete",{"progress":100,"result":result})
            except Exception as error:
                store.update_task(task_id,model_id,kind,"failed",{"progress":0,"message":str(error)})
        executor.submit(run)
        return {"task_id":task_id,"status":"queued"}

    @router.get("/catalog")
    def catalog():
        return {"materials":material_catalog(),"checkpoint":CHECKPOINT,"revision":REVISION}

    @router.post("/capture/rgbd", status_code=201)
    async def rgbd_capture(file: UploadFile = File(...)):
        from uuid import uuid4
        model_id = str(uuid4())
        upload_root = root / "backend" / "uploads"
        upload_root.mkdir(parents=True, exist_ok=True)
        package = upload_root / (model_id + ".zip")
        size = 0
        try:
            with package.open("xb") as output:
                while chunk := await file.read(1024*1024):
                    size += len(chunk)
                    if size > 500*1024*1024:
                        raise HTTPException(413,"Capture package exceeds 500 MB")
                    output.write(chunk)
            folder = model_directory(model_id)
            metadata = ingest_rgbd(package,folder)
            mesh = trimesh.load(folder / "mesh.ply",force="mesh",process=False)
            from .materials import mesh_fingerprint
            calibration = {"meters_per_unit":1,"source":"external metric depth and tracked device poses", "mesh_sha256":mesh_fingerprint(mesh)}
            write_json(folder / "calibration.json",calibration)
            store.version(model_id,"rgbd-capture",metadata)
            return {"model_id":model_id,"status":"complete","calibration":calibration}
        except (ValueError,KeyError,OSError,zipfile.BadZipFile) as error:
            raise HTTPException(422,str(error))
        finally:
            await file.close()

    @router.get("/tasks/{task_id}")
    def task(task_id: str):
        try:
            value = store.get_task(task_id)
            from .access import current_user
            with store.connect() as db:
                model = db.execute("SELECT project_id FROM models WHERE id=?", (value["model_id"],)).fetchone()
                membership = db.execute("SELECT role FROM memberships WHERE project_id=? AND user_id=?", (model[0] if model else "local",current_user.get())).fetchone()
            if not membership:
                raise HTTPException(403,"Project access denied")
            return value
        except KeyError:
            raise HTTPException(404,"Task not found")

    @router.get("/models/{model_id}")
    def status(model_id: str):
        folder=directory(model_id)
        def read(path):
            return json.loads(path.read_text()) if path.exists() else None
        solid=read(folder / "solid/manifest.json")
        calibration=read(folder / "calibration.json")
        room_layout=present_layout(read(folder/'room-layout.json'))
        if room_layout:room_layout['geometry_validation']=geometry_check(room_layout)
        solid_ready=bool(solid and solid['calibration']==calibration and (folder/'mesh.ply').exists())
        if solid_ready:
            from .materials import mesh_fingerprint
            solid_ready=mesh_fingerprint(trimesh.load(folder/'mesh.ply',force='mesh',process=False))==solid['mesh_sha256']
        return {"id":model_id,"calibration":read(folder / "calibration.json"),
                "structural_model_id":(read(folder/'reconstruction.json') or {}).get('structural_model_id'),
                "automatic_structure_available":bool((read(folder/'reconstruction.json') or {}).get('capture_evidence',{}).get('analysis_recommended')),
                "automatic_structure_error":(read(folder/'reconstruction.json') or {}).get('structural_model_error'),
                "solid":solid,"solid_ready":solid_ready,
                "solid_proxy_available":bool(read(folder / "room-layout.json") and read(folder / "room-layout.json").get('solid_boxes')),
                "objects":read(folder / "objects" / "manifest.json"),
                "layout":read(folder / "layout" / "manifest.json"),
                "regions":read(folder / "regions" / "manifest.json"),
                "room_layout":room_layout,
                "object_materials":object_material_assignments(folder) if (folder/"room-layout.json").exists() and (folder/"materials/labeled.glb").exists() else None,
                "object_simulation_ready":bool(room_layout and calibration and room_layout['geometry_validation']['passed']),
                "room_proxy_available":(folder / "room-review.json").exists() or (folder / "room-layout.json").exists(),
                "texture":read(folder / "texture" / "manifest.json"),
                "materials":read(folder / "materials" / "manifest.json"),"versions":store.versions(model_id),
                "surface_available":(folder / "mesh.ply").exists(),
                "simulation_ready":(folder / "calibration.json").exists() and (folder / "materials" / "manifest.json").exists()}

    @router.post("/models/{model_id}/solid-domain")
    def solid_domain(model_id: str,request: SolidRequest):
        folder=directory(model_id)
        if not (folder / "room-layout.json").exists() or not (folder / "calibration.json").exists():
            raise HTTPException(409,"Explicit solid proxy boxes and a matching scale are required; surface pixels cannot infer a solid domain")
        layout=json.loads((folder / "room-layout.json").read_text());calibration=json.loads((folder / "calibration.json").read_text())
        if not layout.get('solid_boxes'):
            raise HTTPException(409,"This proxy predates explicit solids; rebuild it before solid meshing")
        return submit(model_id,"solid-domain",lambda progress:proxy_domain(folder,request.cell_size_m,progress,layout_snapshot=layout,calibration_snapshot=calibration))

    @router.post("/models/{model_id}/solid-domain/import",status_code=201)
    async def import_solid_domain(model_id: str,file: UploadFile = File(...)):
        folder=directory(model_id)
        if not (folder / "calibration.json").exists():
            raise HTTPException(409,"Calibrate the model before assigning a metric solid domain")
        try:
            content=bytearray()
            while chunk:=await file.read(65536):
                content.extend(chunk)
                if len(content)>2*1024*1024:raise ValueError("Solid NPZ exceeds 2 MB")
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if len(archive.infolist())!=3 or set(archive.namelist())!={'nodes_m.npy','tets.npy','labels.npy'} or sum(info.file_size for info in archive.infolist())>2*1024*1024:
                    raise ValueError("Solid NPZ must contain only bounded nodes_m, tets and labels arrays")
            with np.load(io.BytesIO(content),allow_pickle=False) as data:
                value=save_domain(folder,data['nodes_m'],data['tets'],data['labels'],json.loads((folder / "calibration.json").read_text()),
                                  {'source':'explicit user-authored metric tetrahedral domain','file_sha256':hashlib.sha256(content).hexdigest(),'connections':'connectivity supplied by author; no inferred joints'})
            store.version(model_id,'solid-domain',value)
            return value
        except (ValueError,KeyError,OSError,zipfile.BadZipFile) as error:
            raise HTTPException(422,str(error))
        finally:
            await file.close()

    @router.post("/models/{model_id}/auto-structure")
    def auto_structure(model_id: str,request: AutomaticStructureRequest=AutomaticStructureRequest()):
        folder=directory(model_id)
        metadata=json.loads((folder/'reconstruction.json').read_text())
        if not (folder/'room-layout.json').exists() and not metadata.get('capture_evidence',{}).get('analysis_recommended'):
            raise HTTPException(409,'More tracked surface coverage is needed before automatic structure fitting')
        return submit(model_id,'automatic-structure',lambda progress:build_automatic_version(root,store,model_directory,model_id,progress,repair_geometry=request.repair_geometry))

    @router.post("/models/{model_id}/room-proxy")
    def room_proxy(model_id: str,request: RoomProxyRequest):
        from uuid import uuid4
        folder=directory(model_id)
        source=model_id
        if (folder / "room-layout.json").exists():
            source=json.loads((folder / "room-layout.json").read_text())["source_model"]
        source_folder=directory(source)
        if not (source_folder / "room-review.json").exists():
            raise HTTPException(409,"This room needs a reviewed layout before an editable proxy can be built")
        child_id=str(uuid4());child=model_directory(child_id)
        with store.connect() as db:
            parent=db.execute("SELECT project_id FROM models WHERE id=?",(model_id,)).fetchone()
            project=parent[0] if parent else "local"
            db.execute("INSERT INTO models VALUES (?,?,?)",(child_id,project,json.dumps({"source_model":source,"kind":"room-proxy"})))
        def build(progress):
            dimensions=request.model_dump(exclude={"entity_offsets"})
            value=build_room_proxy(child,source,dimensions,progress,entity_offsets=request.entity_offsets)
            store.version(child_id,"room-proxy",value)
            return value
        return {**submit(model_id,"room-proxy",build),"model_id":child_id}

    @router.post("/models/{model_id}/layout")
    def layout(model_id: str):
        folder=directory(model_id)
        run=root / "backend" / "runs" / model_id
        if not (folder / "mesh.ply").exists() or not ((run / "dense/sparse/images.bin").exists() or (folder / "capture.json").exists()):
            raise HTTPException(409,"Observed mesh and registered cameras are required")
        return submit(model_id,"layout",lambda progress:analyze_layout(folder,run,progress))

    @router.post("/models/{model_id}/objects")
    def objects(model_id: str, request: ObjectsRequest):
        folder=directory(model_id)
        run=root / "backend" / "runs" / model_id
        if not (folder / "mesh.ply").exists() or not ((run / "dense/sparse/images.bin").exists() or (folder / "capture.json").exists()):
            raise HTTPException(409,"A real mesh and registered camera views are required")
        checkpoint=Path(os.getenv("SPATIALMIND_OBJECT_MODEL",str(root / "backend/checkpoints/yolo11s-seg.pt")))
        if not checkpoint.is_file():
            raise HTTPException(409,"Install the object segmentation checkpoint first")
        return submit(model_id,"objects",lambda progress:label_objects(folder,run,checkpoint,progress,**request.model_dump()))

    @router.get("/models/{model_id}/objects/mesh")
    def neutral_mesh(model_id: str):
        folder=directory(model_id)
        manifest=folder / "objects/manifest.json"
        if not manifest.exists():
            raise HTTPException(404,"Run object labeling first")
        path=(folder / json.loads(manifest.read_text())["artifact_dir"] / "neutral.glb").resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise HTTPException(404,"Object geometry unavailable")
        return FileResponse(path,media_type="model/gltf-binary")

    @router.post("/models/{model_id}/calibration")
    def calibration(model_id: str, request: CalibrationRequest):
        folder=directory(model_id)
        if not (folder / "mesh.ply").exists():
            raise HTTPException(409,"A surface mesh is required for reference calibration")
        mesh=trimesh.load(folder / "mesh.ply",force="mesh",process=False)
        try:
            value=calibrate(mesh,request.first,request.second,request.distance_m)
        except ValueError as error:
            raise HTTPException(422,str(error))
        write_json(folder / "calibration.json",value)
        store.version(model_id,"calibration",value)
        return value

    @router.post("/models/{model_id}/materials")
    def materials(model_id: str, request: MaterialsRequest):
        folder=directory(model_id)
        if not (folder / "mesh.ply").exists():
            raise HTTPException(409,"A real surface mesh is required")
        if (folder / "capture.json").exists():
            pass
        elif (folder / "reconstruction.json").exists() and json.loads((folder / "reconstruction.json").read_text()).get("reference_scene"):
            raise HTTPException(409,"Reference materials are explicit ground truth; neural inference requires recorded camera views")
        if request.max_views<request.min_views:
            raise HTTPException(422,"max_views must be at least min_views")
        run=root / "backend" / "runs" / model_id
        if not (run / "dense" / "sparse" / "images.bin").exists() and not (folder / "capture.json").exists():
            raise HTTPException(409,"Calibrated dense camera data is missing; reconstruct or import the scan first")
        checkpoint=os.getenv("SPATIALMIND_MATERIAL_MODEL",CHECKPOINT)
        revision=os.getenv("SPATIALMIND_MATERIAL_REVISION",REVISION if checkpoint==CHECKPOINT else None)
        return submit(model_id,"materials",lambda progress:label_model(folder,run,root / "backend" / "checkpoints",progress,checkpoint=checkpoint,revision=revision,**request.model_dump()))

    @router.get("/models/{model_id}/materials/mesh")
    def material_mesh(model_id: str):
        folder=directory(model_id)
        manifest=folder / "materials" / "manifest.json"
        if not manifest.exists():
            raise HTTPException(404,"Run material labeling first")
        artifact=json.loads(manifest.read_text()).get("artifact_dir","materials")
        path=(folder / artifact / "labeled.glb").resolve()
        if not path.is_relative_to(folder.resolve()):
            raise HTTPException(404,"Invalid material artifact")
        if not path.exists():
            raise HTTPException(404,"Run material labeling first")
        return FileResponse(path,media_type="model/gltf-binary")

    @router.post("/models/{model_id}/texture")
    def texture(model_id: str,request: TextureRequest):
        folder=directory(model_id)
        run=root / "backend" / "runs" / model_id
        if not (folder / "mesh.ply").exists():
            raise HTTPException(409,"Texture mapping requires a real surface mesh")
        if not (folder / "capture.json").exists() and not (run / "dense/sparse/images.bin").exists():
            raise HTTPException(409,"Recorded calibrated RGB views are required for texture mapping")
        return submit(model_id,"texture",lambda progress:texture_model(folder,run,progress,**request.model_dump()))

    @router.get("/models/{model_id}/texture/mesh")
    def texture_mesh(model_id: str):
        folder=directory(model_id)
        manifest=folder / "texture/manifest.json"
        if not manifest.exists():
            raise HTTPException(404,"Run texture mapping first")
        path=(folder / json.loads(manifest.read_text())["artifact_dir"] / "textured.glb").resolve()
        if not path.is_relative_to(folder.resolve()) or not path.exists():
            raise HTTPException(404,"Texture artifact missing")
        return FileResponse(path,media_type="model/gltf-binary")

    @router.post("/models/{model_id}/simulations")
    def simulation(model_id: str, request: SimulationRequest):
        folder=directory(model_id)
        if not (folder / "calibration.json").exists() or (request.solver=='surface-network' and not (folder / "materials" / "manifest.json").exists()):
            raise HTTPException(409,"Calibrate scale and label materials before simulation")
        params=request.model_dump()
        if request.hazard=="earthquake" and request.duration_s*request.frequency_hz>500:
            raise HTTPException(422,"Earthquake scenario exceeds 500 cycles; shorten duration or lower frequency")
        mesh=trimesh.load(folder / "mesh.ply",force="mesh",process=False)
        if len(mesh.faces)>200000:
            raise HTTPException(422,"This PC solver accepts at most 200,000 surface faces; use a smaller scan or verified mesh reduction")
        if not np.isfinite(params["source_position"]).all():
            raise HTTPException(422,"Source position must be finite")
        for name,values in params["material_overrides"].items():
            if name not in material_catalog() or any(k not in FIELDS or not np.isfinite(v) or v<=0 or (k=="degradation_c" and v<=20) for k,v in values.items()):
                raise HTTPException(422,"Invalid material property override")
        calibration=json.loads((folder / "calibration.json").read_text())
        if request.solver=='rigid-objects':
            if not (folder/'room-layout.json').exists():raise HTTPException(409,'Object behavior requires an explicit named room proxy')
            layout=present_layout(json.loads((folder/'room-layout.json').read_text()))
            if not geometry_check(layout)['passed']:raise HTTPException(409,'Object geometry is incomplete; repair geometry from the scan before running object scenarios')
            try:object_scene=prepare_scene(folder,params)
            except ValueError as error:raise HTTPException(422,str(error))
            key=hashlib.sha256(json.dumps([OBJECT_VERSION,object_scene],sort_keys=True).encode()).hexdigest()[:24]
        elif request.solver=='solid-fem':
            if not (folder / 'solid/manifest.json').exists():raise HTTPException(409,'Build or import an explicitly defined solid domain first')
            solid=json.loads((folder / 'solid/manifest.json').read_text())
            if solid['calibration']!=calibration:raise HTTPException(409,'Calibration changed; rebuild the solid domain')
            from .materials import mesh_fingerprint
            if mesh_fingerprint(mesh)!=solid['mesh_sha256']:raise HTTPException(409,'Surface geometry changed; rebuild the solid domain')
            key=hashlib.sha256(json.dumps([FEM_VERSION,solid,params,material_catalog()],sort_keys=True).encode()).hexdigest()[:24]
        else:
            materials=json.loads((folder / "materials" / "manifest.json").read_text())
            key=scenario_key(params,calibration,materials)
        target=folder / "simulations" / key
        if (target / "summary.json").exists():
            return {"status":"complete","cached":True,"result":json.loads((target / "summary.json").read_text())}
        if request.solver=='rigid-objects':
            return submit(model_id,"simulation",lambda progress:run_objects(folder,target,params,progress,snapshot=object_scene))
        if request.solver=='solid-fem':
            return submit(model_id,"simulation",lambda progress:run_solid_fem(folder,target,params,progress,solid_snapshot=solid))
        return submit(model_id,"simulation",lambda progress:run_simulation(folder,target,params,progress,calibration_snapshot=calibration,material_snapshot=materials))

    @router.get("/models/{model_id}/simulations/{simulation_id}/{asset}")
    def results(model_id: str, simulation_id: str, asset: Literal["summary.json","preview.json","fields.npz","fire-fields.json"]):
        base=directory(model_id) / "simulations"
        path=(base / simulation_id).resolve()
        if path.parent!=base.resolve() or not (path / asset).exists():
            raise HTTPException(404,"Simulation artifact not found")
        return FileResponse(path / asset)

    @router.get("/models/{model_id}/export")
    def export(model_id: str):
        folder=directory(model_id)
        output=folder / "export.zip"
        if (folder/"room-layout.json").exists() and (folder/"materials/labeled.glb").exists():
            write_json(folder/"object-materials.json",object_material_assignments(folder))
        calibration=json.loads((folder / "calibration.json").read_text()) if (folder / "calibration.json").exists() else None
        manifest={"schema":"spatialmind-export/v1","model_id":model_id,"up_axis":"Y","calibration":calibration,
                  "unity":"Import materials/labeled.glb with a glTF importer; named material groups preserve labels.",
                  "gazebo":"Open world.sdf for a lit interior cutaway or world-full.sdf for every wall; model.sdf is the full static asset. All collisions remain complete. No hazard solver is exported.",
                  "semantic_faces":"materials/faces.npz indexes mesh.ply exactly; unknown=0.","physics":material_catalog()}
        temporary=output.with_suffix(".tmp")
        with zipfile.ZipFile(temporary,"w",compression=zipfile.ZIP_DEFLATED) as archive:
            for name in ["model.glb","mesh.ply","mesh.obj","point-cloud.ply","reconstruction.json","calibration.json",
                         "object-materials.json","room-layout.json","room-entities.npz"]:
                if (folder / name).exists():
                    archive.write(folder / name,name)
            material_manifest=folder / "materials" / "manifest.json"
            if material_manifest.exists():
                portable_materials=json.loads(material_manifest.read_text())
                artifact=portable_materials.get("artifact_dir","materials")
                material_root=(folder / artifact).resolve()
                if material_root.is_relative_to(folder.resolve()):
                    portable_materials['artifact_dir']='materials'
                    archive.writestr('materials/manifest.json',json.dumps(portable_materials,indent=2))
                    for name in ["labeled.glb","faces.npz"]:
                        if (material_root / name).exists():
                            archive.write(material_root / name,"materials/" + name)
            texture_manifest=folder / "texture/manifest.json"
            if texture_manifest.exists():
                texture_summary=json.loads(texture_manifest.read_text())
                texture_root=(folder / texture_summary["artifact_dir"]).resolve()
                if texture_root.is_relative_to(folder.resolve()):
                    archive.write(texture_manifest,"texture/manifest.json")
                    for name in ["textured.glb","atlas.png","faces.npz"]:
                        if (texture_root / name).exists():
                            archive.write(texture_root / name,"texture/"+name)
            object_manifest=folder / "objects/manifest.json"
            if object_manifest.exists():
                object_root=(folder / json.loads(object_manifest.read_text())["artifact_dir"]).resolve()
                if object_root.is_relative_to(folder.resolve()):
                    archive.write(object_manifest,"objects/manifest.json")
                    for name in ["neutral.glb","faces.npz","detections.json"]:
                        if (object_root / name).exists():
                            archive.write(object_root / name,"objects/"+name)
            manifest["object_faces"]="objects/faces.npz indexes mesh.ply exactly; instance 0 means unassigned. Bounds are observed surface bounds, not complete solids."
            manifest['gazebo_missions']='Use scripts/new-gazebo-mission.ps1 with this full ZIP. Requires a saved generated structure and calibration; builds a separate Gazebo-only robot mission with earthquake, extinguished-fire or post-recession flood aftermath. Default scale preserves saved dimensions.'
            if (folder / "layout/manifest.json").exists():
                archive.write(folder / "layout/manifest.json","layout/manifest.json")
            if (folder / "regions/manifest.json").exists():
                archive.write(folder / "regions/manifest.json","regions/manifest.json")
            if (folder / 'solid/manifest.json').exists():
                solid=json.loads((folder / 'solid/manifest.json').read_text());solid_root=(folder / solid['artifact_dir']).resolve()
                if solid_root.is_relative_to(folder.resolve()):
                    archive.write(folder / 'solid/manifest.json','solid/manifest.json')
                    archive.write(solid_root / 'domain.npz','solid/domain.npz')
            scale=calibration["meters_per_unit"] if calibration else 1
            if (folder / "mesh.obj").exists():
                manifest["gazebo_export"]=write_gazebo_export(archive,folder,scale)
            archive.writestr("manifest.json",json.dumps(manifest,indent=2))
        temporary.replace(output)
        return FileResponse(output,filename=f"{model_id}-spatialmind.zip",media_type="application/zip")

    return router,store
