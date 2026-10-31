"""Observed calibrated RGB texture atlas, preserving original face identity."""
from __future__ import annotations

import json
import math
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh
from PIL import Image

from .materials import Camera, mesh_fingerprint, project_visible_faces, registered_views
from .storage import write_json
from .ray_acceleration import AVAILABLE as ACCELERATED


def camera_triangles(mesh, camera: Camera, source_to_world):
    source=trimesh.transform_points(mesh.triangles.reshape(-1,3),np.linalg.inv(source_to_world))
    points=(source@camera.R.T+camera.t).reshape(-1,3,3)
    q=points@camera.K.T
    uv=q[:,:,:2]/np.maximum(q[:,:,2:3],1e-9)
    a=uv[:,1]-uv[:,0]; b=uv[:,2]-uv[:,0]
    area=np.abs(a[:,0]*b[:,1]-a[:,1]*b[:,0])*.5
    valid=(points[:,:,2]>1e-8).all(axis=1)&(uv[:,:,0]>=0).all(axis=1)&(uv[:,:,0]<camera.width-1).all(axis=1)&(uv[:,:,1]>=0).all(axis=1)&(uv[:,:,1]<camera.height-1).all(axis=1)
    area[~valid]=0
    return points,area


def choose_views(mesh,cameras,transform,progress):
    selected=np.full(len(mesh.faces),-1,dtype=np.int16)
    best=np.zeros(len(mesh.faces))
    for index,camera in enumerate(cameras):
        progress(5+int(55*index/max(len(cameras),1)),f"Checking texture visibility in view {index+1}/{len(cameras)}")
        dummy=np.zeros((camera.height,camera.width),np.uint8)
        visible,_,_=project_visible_faces(mesh,camera,transform,dummy,np.ones(dummy.shape,np.float32))
        _,area=camera_triangles(mesh,camera,transform)
        update=visible[area[visible]>best[visible]]
        selected[update]=index; best[update]=area[update]
    return selected


def bilinear(image,uv):
    h,w=image.shape[:2]
    x=np.clip(uv[...,0],0,w-1); y=np.clip(uv[...,1],0,h-1)
    x0=np.floor(x).astype(int); y0=np.floor(y).astype(int)
    x1=np.minimum(x0+1,w-1); y1=np.minimum(y0+1,h-1)
    ax=(x-x0)[...,None]; ay=(y-y0)[...,None]
    values=(image[y0,x0]*(1-ax)*(1-ay)+image[y0,x1]*ax*(1-ay)+image[y1,x0]*(1-ax)*ay+image[y1,x1]*ax*ay)
    return np.clip(np.rint(values),0,255).astype(np.uint8)


def make_atlas(mesh,cameras,images,transform,selected,*,tile_size=12):
    """Per-face independent UV cells with a two-pixel observed-color gutter.

    Camera sampling uses 3D barycentric points then perspective projection, not
    affine interpolation of pixel UVs. Seams duplicate vertices, never reorder
    or remove source faces. Texture vertices therefore map back to original IDs.
    """
    if not len(mesh.faces) or not 8<=tile_size<=32 or len(selected)!=len(mesh.faces) or np.any((selected<-1)|(selected>=len(cameras))):
        raise ValueError("Invalid texture cell size or face selection")
    cells=math.ceil(math.sqrt(len(mesh.faces)))
    edge=1 << max(0,math.ceil(math.log2(max(cells*tile_size,1))))
    if edge>8192 or len(mesh.faces)>200000:
        raise ValueError("Texture budget exceeded: reduce face count or tile size")
    atlas=np.zeros((edge,edge,3),np.uint8)
    indices=np.arange(len(mesh.faces))
    origins=np.column_stack([indices%cells,indices//cells])*tile_size
    y,x=np.mgrid[:tile_size,:tile_size]
    b1=(x.ravel()-2)/(tile_size-5); b2=(y.ravel()-2)/(tile_size-5)
    bary=np.maximum(np.column_stack([1-b1-b2,b1,b2]),0)
    bary/=bary.sum(axis=1,keepdims=True)
    original_colors=np.asarray(mesh.visual.vertex_colors)[:,:3]
    if len(original_colors)!=len(mesh.vertices):
        original_colors=np.full((len(mesh.vertices),3),115,np.uint8)
    for camera_id in [-1,*range(len(cameras))]:
        ids=np.flatnonzero(selected==camera_id)
        if not len(ids):
            continue
        camera_points=None
        if camera_id>=0:
            camera_points,_=camera_triangles(mesh,cameras[camera_id],transform)
            image=np.asarray(images[camera_id].convert("RGB"),dtype=np.float32)
        for start in range(0,len(ids),256):
            chunk=ids[start:start+256]
            if camera_id<0:
                samples=np.einsum("pc,fcj->fpj",bary,original_colors[mesh.faces[chunk]])
                samples=np.clip(np.rint(samples),0,255).astype(np.uint8)
            else:
                points=np.einsum("pc,fcj->fpj",bary,camera_points[chunk])
                projected=points@cameras[camera_id].K.T
                pixels=projected[:,:,:2]/projected[:,:,2:3]
                samples=bilinear(image,pixels)
            for local,face_id in enumerate(chunk):
                ox,oy=origins[face_id]
                atlas[oy:oy+tile_size,ox:ox+tile_size]=samples[local].reshape(tile_size,tile_size,3)
    corners=np.array([[2,2],[tile_size-3,2],[2,tile_size-3]],float)
    uv=(origins[:,None,:]+corners+.5)/edge
    uv[:,:,1]=1-uv[:,:,1] # trimesh flips this back to glTF's top-left origin.
    textured=trimesh.Trimesh(vertices=mesh.triangles.reshape(-1,3),faces=np.arange(len(mesh.faces)*3).reshape(-1,3),process=False)
    material=trimesh.visual.material.PBRMaterial(baseColorTexture=Image.fromarray(atlas),metallicFactor=0,roughnessFactor=.9,doubleSided=True)
    textured.visual=trimesh.visual.texture.TextureVisuals(uv=uv.reshape(-1,2),material=material)
    textured.metadata={"source_face_order":"identical to mesh.ply","source_mesh_sha256":mesh_fingerprint(mesh)}
    return textured,Image.fromarray(atlas)


def texture_model(model_dir: Path,run_dir: Path,progress,*,max_views=12,tile_size=12):
    mesh=trimesh.load(model_dir / "mesh.ply",force="mesh",process=False)
    if not len(mesh.faces):
        raise ValueError("Texture mapping requires an observed surface mesh")
    cameras,transform,image_root=registered_views(model_dir,run_dir)
    if not cameras:
        raise ValueError("No recorded calibrated RGB views available")
    cameras=[cameras[i] for i in np.unique(np.linspace(0,len(cameras)-1,min(max_views,len(cameras))).astype(int))]
    images=[Image.open(image_root / camera.name).convert("RGB") for camera in cameras]
    for camera,image in zip(cameras,images):
        if image.size!=(camera.width,camera.height):
            raise ValueError("Texture source does not match its calibrated camera")
    selected=choose_views(mesh,cameras,transform,progress)
    progress(65,"Building observed RGB texture atlas")
    textured,atlas=make_atlas(mesh,cameras,images,transform,selected,tile_size=tile_size)
    artifact="texture-versions/"+str(uuid4())
    output=model_dir / artifact
    output.mkdir(parents=True)
    atlas.save(output / "atlas.png")
    textured.export(output / "textured.glb")
    np.savez_compressed(output / "faces.npz",camera_index=selected,source_face=np.arange(len(mesh.faces)))
    summary={"artifact_dir":artifact,"mesh_sha256":mesh_fingerprint(mesh),"faces":len(mesh.faces),
             "visibility_backend":"numba-cpu-bvh" if ACCELERATED else "trimesh-rtree",
             "views":[camera.name for camera in cameras],"atlas_size":list(atlas.size),"tile_size":tile_size,
             "observed_texture_fraction":float(np.mean(selected>=0)),
             "selection":"largest projected triangle among centroid-visible, fully in-frame views",
             "fallback":"interpolated original observed vertex colors; no unseen content generated",
             "limitation":"Centroid visibility does not independently resolve an occluder smaller than a mesh triangle. UV seams preserve original geometry and face order."}
    write_json(output / "manifest.json",summary)
    write_json(model_dir / "texture" / "manifest.json",summary)
    progress(100,"Texture atlas saved")
    return summary
