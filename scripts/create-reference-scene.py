"""Known-scale analytic room for scenario verification; never passed off as a scan."""
import hashlib
import sys
from pathlib import Path
import numpy as np
import trimesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.materials import CLASSES,COLORS,export_labeled_mesh,mesh_fingerprint
from backend.app.storage import write_json

root=Path(__file__).resolve().parents[1]
folder=root / "backend/models/reference-room"
folder.mkdir(parents=True,exist_ok=True)
vertices=np.array([[-3,0,-2],[3,0,-2],[3,0,2],[-3,0,2],[-3,3,-2],[3,3,-2],[3,3,2],[-3,3,2]],float)
faces=np.array([[0,2,1],[0,3,2],[4,5,6],[4,6,7],[0,1,5],[0,5,4],[1,2,6],[1,6,5],[2,3,7],[2,7,6],[3,0,4],[3,4,7]])
labels=np.array([4,4,5,5,3,3,1,1,2,2,1,1],np.uint8)
mesh=trimesh.Trimesh(vertices,faces,process=False)
mesh.visual.face_colors=np.array(COLORS,dtype=np.uint8)[labels]
mesh.export(folder / "mesh.ply"); mesh.export(folder / "mesh.obj"); mesh.export(folder / "model.glb")
mesh=trimesh.load(folder / "mesh.ply",force="mesh",process=False)
# Face-color PLY can duplicate vertices. Load its exact face order before fingerprinting.
trimesh.points.PointCloud(mesh.vertices).export(folder / "point-cloud.ply")
materials=folder / "materials"
materials.mkdir(exist_ok=True)
np.savez_compressed(materials / "faces.npz",labels=labels,confidence=np.ones(len(labels)),observations=np.zeros(len(labels)))
export_labeled_mesh(mesh,labels,materials / "labeled.glb")
manifest={"checkpoint":"reference-scene/manual-ground-truth","revision":"1","device":"none","classes":CLASSES,"colors":COLORS,
          "mesh_sha256":mesh_fingerprint(mesh),"labels_sha256":hashlib.sha256(labels.tobytes()).hexdigest(),
          "faces":len(labels),"views":0,"known_fraction":1,"counts":{name:int(np.sum(labels==i)) for i,name in enumerate(CLASSES)},
          "reference_scene":True,"limitation":"Synthetic 6 × 4 × 3 m room with explicitly assigned materials, not learned predictions or a scanned building."}
write_json(materials / "manifest.json",manifest)
write_json(folder / "calibration.json",{"meters_per_unit":1,"mesh_sha256":mesh_fingerprint(mesh),"source":"synthetic reference coordinates explicitly defined in meters"})
write_json(folder / "reconstruction.json",{"representation":"surface-mesh","reference_scene":True,"geometry_source":"synthetic known-scale verification room",
           "mesh_vertices":len(mesh.vertices),"mesh_faces":len(mesh.faces),"spatial_frame":{"applied":True,"source":"explicit Y-up reference coordinates"}})
print("Created reference-room: synthetic 6 x 4 x 3 m verification scene")
