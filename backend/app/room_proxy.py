"""Editable, video-reviewed room proxy; dimensions and unseen structure are assumptions."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import trimesh

from .materials import CLASSES,COLORS,mesh_fingerprint
from .storage import write_json


DEFAULT_DIMENSIONS={"width_m":3.2,"length_m":3.6,"height_m":2.75}
LIMITATION="Editable video-derived approximation with assumed dimensions and object placement. This is not the recovered scan, a measured floor plan, or confirmed internal structure. Surface labels are reviewed appearance assumptions; physical properties remain illustrative."


def panel_box(size,spacing=.28):
    """Closed cuboid with matching edge subdivisions, avoiding triangle T-junctions."""
    axes=[np.linspace(-s/2,s/2,max(1,math.ceil(s/spacing))+1) for s in size]
    vertices=[];faces=[];lookup={}
    def vertex(point):
        key=tuple(np.round(point,12))
        if key not in lookup:
            lookup[key]=len(vertices);vertices.append(point)
        return lookup[key]
    for axis in range(3):
        a,b=[i for i in range(3) if i!=axis]
        for sign in [-1,1]:
            for ia in range(len(axes[a])-1):
                for ib in range(len(axes[b])-1):
                    quad=[]
                    for da,db in [(0,0),(1,0),(1,1),(0,1)]:
                        point=np.zeros(3);point[axis]=sign*size[axis]/2
                        point[a]=axes[a][ia+da];point[b]=axes[b][ib+db];quad.append(vertex(point))
                    for triangle in [[quad[0],quad[1],quad[2]],[quad[0],quad[2],quad[3]]]:
                        points=np.asarray([vertices[i] for i in triangle]);normal=np.cross(points[1]-points[0],points[2]-points[0])
                        if normal[axis]*sign<0:triangle[1],triangle[2]=triangle[2],triangle[1]
                        faces.append(triangle)
    return trimesh.Trimesh(vertices,faces,process=False)


def build_room_proxy(output: Path, source_model: str, dimensions: dict, progress, *, entity_offsets=None):
    width,length,height=[float(dimensions[name]) for name in ["width_m","length_m","height_m"]]
    if not np.isfinite([width,length,height]).all() or not (2<=width<=12 and 2.8<=length<=12 and 2.2<=height<=6):
        raise ValueError("Proxy dimensions require width 2–12 m, length 2.8–12 m and height 2.2–6 m")
    output.mkdir(parents=True,exist_ok=True)
    progress(5,"Building editable walls, openings and observed furniture")
    parts=[];entities={};solid_boxes=[]
    def add(name,entity,center,size,material,*,angle=0,observed_at=None,geometry=None):
        mesh=geometry.copy() if geometry is not None else panel_box(size)
        if angle:
            mesh.apply_transform(trimesh.transformations.rotation_matrix(angle,[0,1,0]))
        mesh.apply_translation(center)
        mesh.visual.face_colors=[185,185,185,255]
        parts.append((name,entity,material,mesh))
        if geometry is None and (name.startswith("wall.") or name=="floor.slab"):
            solid_boxes.append({"name":name,"center":list(center),"size":list(size),"material":material,
                                "source":"explicit proxy solid; material promoted from surface appearance as a reference assumption"})
        item=entities.setdefault(entity,{"label":entity.replace('_',' ').title(),"parts":[],"materials":set(),"source_times_s":set()})
        item["parts"].append(name);item["materials"].add(material)
        if observed_at is not None:
            item["source_times_s"].add(observed_at)
    halfw,halfl=width/2,length/2
    wall_thickness=.08;floor_thickness=.12
    add("floor.slab","floor",[0,-floor_thickness/2,0],[width,floor_thickness,length],"tile",observed_at=4.)
    def wall(side,opening=None):
        horizontal=side in {"front","back"};span=width if horizontal else length
        def section(tag,a,b,low,high):
            if b-a<.001 or high-low<.001:return
            center=[(a+b)/2,(low+high)/2,(halfl if side=="front" else -halfl)] if horizontal else [(halfw if side=="right" else -halfw),(low+high)/2,(a+b)/2]
            size=[b-a,high-low,wall_thickness] if horizontal else [wall_thickness,high-low,b-a]
            add(f"wall.{side}.{tag}",f"{side}_wall",center,size,"plaster",observed_at=18. if side=="front" else 8. if side=="right" else 28.)
        if opening is None:section("panel",-span/2,span/2,0,height);return
        u,w,sill,h=opening;lo,hi=u-w/2,u+w/2
        section("left",-span/2,lo,0,height);section("right",hi,span/2,0,height)
        section("below",lo,hi,0,sill);section("above",lo,hi,sill+h,height)
    door_u=width*.22;door_w=.76;door_h=2.05
    window_u=-width*.23;window_w=.9;window_h=.95;window_sill=1.05
    wall("front",(door_u,door_w,0,door_h));wall("back",(window_u,window_w,window_sill,window_h))
    wall("right");wall("left",(-length*.32,.85,window_sill,window_h))
    add("door.panel","door",[door_u,door_h/2,halfl],[door_w,.0+door_h,.035],"wood",observed_at=16.)
    for side,u,ww in [("back",window_u,window_w),("left",-length*.32,.85)]:
        horizontal=side=="back"
        center=[u,window_sill+window_h/2,-halfl] if horizontal else [-halfw,window_sill+window_h/2,u]
        size=[ww,window_h,.012] if horizontal else [.012,window_h,ww]
        add(f"window.{side}.pane",f"{side}_window",center,size,"glass",observed_at=28.)
        for i in range(5):
            local=u-ww/2+ww*i/4
            center=[local,window_sill+window_h/2,-halfl+.025] if horizontal else [-halfw+.025,window_sill+window_h/2,local]
            size=[.018,window_h,.018]
            add(f"window.{side}.bar{i}",f"{side}_window",center,size,"metal",observed_at=28.)
    # Relative arrangement is reviewed from the full pan; metric size is a reference assumption.
    bx=-halfw+.5;bz=length*.07;bed_w=.85;bed_l=1.95;bed_top=.52
    add("bed.mattress","bed",[bx,bed_top,bz],[bed_w,.12,bed_l],"fabric",observed_at=23.)
    for x in [-1,1]:
        add(f"bed.rail{x}","bed",[bx+x*(bed_w/2+.015),.42,bz],[.035,.04,bed_l+.1],"metal",observed_at=23.)
        for z in [-1,1]:
            add(f"bed.leg{x}.{z}","bed",[bx+x*bed_w/2,.21,bz+z*bed_l/2],[.035,.42,.035],"metal",observed_at=23.)
    for z in [-1,1]:
        add(f"bed.end{z}","bed",[bx,.65,bz+z*(bed_l/2+.035)],[bed_w+.1,.035,.035],"metal",observed_at=23.)
    add("bed.pillow","pillow",[bx,.63,bz+bed_l*.31],[.62,.1,.4],"fabric",observed_at=23.)
    # Open cupboard, with doors and shelves rather than one opaque box.
    cx=width*.22;cz=-halfl+.28;cw=.8;cd=.48;ch=2.08
    add("cupboard.back","cupboard",[cx,ch/2,cz-cd/2],[cw,ch,.025],"wood",observed_at=1.)
    for x in [-1,1]:
        add(f"cupboard.side{x}","cupboard",[cx+x*cw/2,ch/2,cz],[.025,ch,cd],"wood",observed_at=1.)
    for y in [0,.65,1.3,ch]:
        add(f"cupboard.shelf{y}","cupboard",[cx,y+.012,cz],[cw,.025,cd],"wood",observed_at=1.)
    for x in [-1,1]:
        hinge=cx+x*cw/2;angle=x*math.radians(70)
        door_center=[hinge-x*math.cos(angle)*cw/4,ch/2,cz+cd/2+math.sin(abs(angle))*cw/4]
        add(f"cupboard.door{x}","cupboard",door_center,[cw/2,ch,.025],"wood",angle=angle,observed_at=1.)
    # Keep the chair back clear of the open cupboard doors and shelves.
    chair_x=cx;chair_z=-halfl+1.18;seat_y=.44
    add("chair.seat","chair",[chair_x,seat_y,chair_z],[.43,.045,.42],"plastic",observed_at=3.)
    add("chair.back","chair",[chair_x,.69,chair_z-.21],[.43,.52,.035],"plastic",observed_at=3.)
    for x in [-1,1]:
        for z in [-1,1]:
            add(f"chair.leg{x}.{z}","chair",[chair_x+x*.18,.21,chair_z+z*.17],[.04,.42,.04],"plastic",observed_at=3.)
        add(f"chair.arm{x}","chair",[chair_x+x*.24,.65,chair_z],[.035,.035,.43],"plastic",observed_at=3.)
    # Shelf, mirror and towel are on the wall passed before the door in the video.
    shelf_z=-length*.12;mirror_y=1.65
    add("shelf.top","shelf",[halfw-.17,.93,shelf_z],[.32,.035,.95],"wood",observed_at=9.)
    add("mirror.pane","mirror",[halfw-.052,mirror_y,shelf_z],[.015,.78,.53],"glass",observed_at=9.)
    for i in range(5):
        h=.17+.018*(i%3)
        add(f"toiletries.bottle{i}","toiletries",[halfw-.18,.95+h/2,shelf_z-.35+i*.16],[.055,h,.055],"plastic",observed_at=9.)
    add("towel.cloth","towel",[halfw-.065,1.47,length*.23],[.035,.62,.51],"fabric",observed_at=13.)
    add("towel.rail","towel",[halfw-.08,1.78,length*.23],[.035,.025,.6],"metal",observed_at=13.)
    desk_x=-halfw+.47;desk_z=-halfl+.38
    add("desk.cover","desk",[desk_x,.72,desk_z],[.8,.035,.59],"fabric",observed_at=26.)
    for x in [-1,1]:
        for z in [-1,1]:
            add(f"desk.leg{x}.{z}","desk",[desk_x+x*.33,.35,desk_z+z*.23],[.035,.7,.035],"unknown",observed_at=26.)
    add("fan.guard","fan",[desk_x,.93,desk_z],[.22,.22,.045],"plastic",observed_at=26.,geometry=trimesh.creation.cylinder(radius=.11,height=.045,sections=24))
    add("fan.stand","fan",[desk_x,.8,desk_z],[.035,.13,.035],"plastic",observed_at=26.)
    add("fan.base","fan",[desk_x,.75,desk_z],[.16,.025,.11],"plastic",observed_at=26.)
    add("laptop.base","laptop",[bx,.6,bz-.58],[.33,.025,.23],"unknown",observed_at=25.)
    add("laptop.screen","laptop",[bx,.71,bz-.67],[.33,.21,.016],"unknown",observed_at=25.)
    add("backpack.body","backpack",[-halfw+.87,.18,-halfl+.55],[.28,.36,.2],"fabric",observed_at=27.)
    basket=trimesh.creation.annulus(r_min=.14,r_max=.16,height=.45,sections=24)
    basket.apply_transform(trimesh.transformations.rotation_matrix(-math.pi/2,[1,0,0]))
    add("hamper.body","laundry_basket",[-halfw+.26,.225,halfl-.26],[.32,.45,.32],"plastic",observed_at=20.,geometry=basket)
    for i in [-1,1]:
        shoe=trimesh.creation.icosphere(subdivisions=1);shoe.apply_scale([.12,.025,.045])
        add(f"shoes.slipper{i}","shoes",[halfw-.52+i*.09,.025,-length*.05],[.24,.05,.09],"unknown",observed_at=10.,geometry=shoe)
    offsets=entity_offsets or {}
    movable={"bed","pillow","cupboard","chair","shelf","mirror","toiletries","towel","desk","fan","laptop","backpack","laundry_basket","shoes"}
    for key,offset in offsets.items():
        value=np.asarray(offset,float)
        if key not in movable or value.shape!=(3,) or not np.isfinite(value).all() or np.max(np.abs(value))>10:
            raise ValueError("Object offsets must identify a movable object and contain three finite values within ±10 m")
        if key in {"bed","cupboard","chair","desk","backpack","laundry_basket","shoes"} and abs(value[1])>1e-8:
            raise ValueError("Floor-standing objects must stay on the assumed floor")
    parents={"pillow":"bed","laptop":"bed","fan":"desk","toiletries":"shelf"}
    for _,entity,_,mesh in parts:
        offset=offsets.get(entity,offsets.get(parents.get(entity),[0,0,0]))
        mesh.apply_translation(offset)
        if entity in movable and (mesh.bounds[0,0]<-halfw-.001 or mesh.bounds[1,0]>halfw+.001 or mesh.bounds[0,2]<-halfl-.001 or mesh.bounds[1,2]>halfl+.001):
            raise ValueError("Object placement extends outside the assumed room footprint")
    # Geometry provenance and exact face mapping are retained independently of display colors.
    progress(65,"Saving separate components and surface material assumptions")
    scene=trimesh.Scene();labels=[];face_entities=[];offset=0;entity_ids={name:i+1 for i,name in enumerate(entities)}
    for name,entity,material,mesh in parts:
        scene.add_geometry(mesh,node_name=name,geom_name=name+".geometry")
        labels.extend([CLASSES.index(material)]*len(mesh.faces));face_entities.extend([entity_ids[entity]]*len(mesh.faces));offset+=len(mesh.faces)
    combined=trimesh.util.concatenate([p[3] for p in parts]);combined.export(output / "mesh.ply")
    combined=trimesh.load(output / "mesh.ply",force="mesh",process=False);combined.export(output / "mesh.obj")
    scene.export(output / "model.glb");trimesh.points.PointCloud(combined.vertices).export(output / "point-cloud.ply")
    labels=np.asarray(labels,np.uint8);face_entities=np.asarray(face_entities,np.uint16);fingerprint=mesh_fingerprint(combined)
    assert len(labels)==len(combined.faces)
    materials=output / "materials";materials.mkdir(exist_ok=True)
    np.savez_compressed(materials / "faces.npz",labels=labels,confidence=np.ones(len(labels)),observations=np.zeros(len(labels),np.uint16))
    colored=trimesh.Scene();offset=0
    for name,entity,material,mesh in parts:
        part=mesh.copy();material_id=CLASSES.index(material)
        part.visual.face_colors=np.asarray(COLORS[material_id]+[255])
        part.metadata={"material_label":material,"entity":entity,"source_face_indices":list(range(offset,offset+len(mesh.faces)))}
        colored.add_geometry(part,node_name=name,geom_name=name+".geometry")
        offset+=len(mesh.faces)
    colored.export(materials / "labeled.glb")
    manifest={"checkpoint":"reviewed video appearance + explicit reference assumptions","revision":"room-proxy-v1","device":"none",
              "classes":CLASSES,"colors":COLORS,"mesh_sha256":fingerprint,"labels_sha256":hashlib.sha256(labels.tobytes()).hexdigest(),
              "faces":len(labels),"views":0,"known_fraction":float(np.mean(labels!=0)),"reference_scene":True,
              "counts":{name:int(np.sum(labels==i)) for i,name in enumerate(CLASSES)},"limitation":LIMITATION}
    write_json(materials / "manifest.json",manifest)
    entities_out=[]
    for entity,item in entities.items():
        face_ids=np.flatnonzero(face_entities==entity_ids[entity]);points=combined.vertices[np.unique(combined.faces[face_ids])]
        entities_out.append({**item,"key":entity,"movable":entity in movable,"id":entity_ids[entity],"materials":sorted(item["materials"]),"source_times_s":sorted(item["source_times_s"]),
                             "observed_bounds":[points.min(0).tolist(),points.max(0).tolist()],"geometry_source":"editable approximate proxy"})
    np.savez_compressed(output / "room-entities.npz",entities=face_entities)
    layout={"schema":"spatialmind-room-proxy/v1","source_model":source_model,"dimensions":dimensions,"entities":entities_out,
            "entity_offsets":offsets,
            "solid_boxes":solid_boxes,
            "measurement_status":"assumed reference dimensions","placement_source":"reviewed video sweep; approximate relative placement",
            "recommended_support_band_m":.16,"hidden_geometry_prefixes":["wall.front","wall.right","door."],
            "mesh_sha256":fingerprint,"limitation":LIMITATION}
    write_json(output / "room-layout.json",layout)
    write_json(output / "calibration.json",{"meters_per_unit":1.,"mesh_sha256":fingerprint,"source":layout["measurement_status"],"measurement_status":"assumed"})
    write_json(output / "reconstruction.json",{"representation":"surface-mesh","quality":"inferred-room-proxy","reference_scene":True,
               "source_model":source_model,"geometry_source":"editable video-reviewed geometric approximation",
               "mesh_vertices":len(combined.vertices),"mesh_faces":len(combined.faces),"point_count":len(combined.vertices),
               "spatial_frame":{"applied":True,"source":"explicit reference Y-up coordinates","source_to_world":np.eye(4).tolist()},
               "capture_evidence":{"analysis_recommended":False,"guidance":LIMITATION}})
    progress(100,"Editable room proxy and scenario assumptions saved")
    return {"model_id":output.name,"room_layout":layout,"mesh_faces":len(combined.faces)}
