"""Bounded-memory closest-hit triangle BVH for calibrated visibility queries."""
from __future__ import annotations

import os
import numpy as np

try:
    from numba import njit, prange, set_num_threads
    set_num_threads(min(4,os.cpu_count() or 1))
    AVAILABLE=True
except ImportError:
    AVAILABLE=False


if AVAILABLE:
    @njit(cache=False)
    def _entry(low,high,origin,direction,best):
        near=0.; far=best
        for axis in range(3):
            if abs(direction[axis])<1e-15:
                if origin[axis]<low[axis] or origin[axis]>high[axis]: return np.inf
            else:
                a=(low[axis]-origin[axis])/direction[axis]
                b=(high[axis]-origin[axis])/direction[axis]
                near=max(near,min(a,b)); far=min(far,max(a,b))
                if near>far: return np.inf
        return near if far>=0 else np.inf

    @njit(cache=False)
    def _triangle(triangle,origin,direction):
        a=triangle[1]-triangle[0]; b=triangle[2]-triangle[0]
        p=np.cross(direction,b); determinant=np.dot(a,p)
        if abs(determinant)<1e-14: return np.inf
        inverse=1/determinant; delta=origin-triangle[0]
        u=np.dot(delta,p)*inverse
        if u < -1e-9 or u>1+1e-9: return np.inf
        q=np.cross(delta,a); v=np.dot(direction,q)*inverse
        if v < -1e-9 or u+v>1+1e-9: return np.inf
        distance=np.dot(b,q)*inverse
        return distance if distance>1e-9 else np.inf

    # Disk caches pickle the import name. Tests import backend.app while the
    # service imports app; process-local compilation works under both names.
    @njit(cache=False,parallel=True)
    def _nearest(triangles,order,lows,highs,children,spans,origins,directions):
        result=np.full(len(origins),-1,np.int64)
        for ray in prange(len(origins)):
            origin=origins[ray]; direction=directions[ray]
            stack=np.empty(64,np.int64); stack[0]=0; size=1
            best=np.inf; face=-1
            while size:
                size-=1; node=stack[size]
                if not np.isfinite(_entry(lows[node],highs[node],origin,direction,best)): continue
                if children[node,0]<0:
                    start,count=spans[node]
                    for offset in range(start,start+count):
                        candidate=order[offset]
                        distance=_triangle(triangles[candidate],origin,direction)
                        if np.isfinite(distance) and (distance<best-1e-9 or (abs(distance-best)<=1e-9 and (face<0 or candidate<face))):
                            best=distance; face=candidate
                else:
                    left,right=children[node]
                    left_entry=_entry(lows[left],highs[left],origin,direction,best)
                    right_entry=_entry(lows[right],highs[right],origin,direction,best)
                    # Visit the nearer child first so later boxes can be pruned.
                    if left_entry<right_entry:
                        if np.isfinite(right_entry): stack[size]=right; size+=1
                        if np.isfinite(left_entry): stack[size]=left; size+=1
                    else:
                        if np.isfinite(left_entry): stack[size]=left; size+=1
                        if np.isfinite(right_entry): stack[size]=right; size+=1
            result[ray]=face
        return result


class RayBVH:
    def __init__(self,triangles):
        self.triangles=np.asarray(triangles,dtype=np.float64)
        if not len(self.triangles) or self.triangles.ndim!=3 or self.triangles.shape[1:]!=(3,3):
            raise ValueError("BVH requires a nonempty triangle mesh")
        self.order=np.arange(len(triangles),dtype=np.int64)
        tri_low=self.triangles.min(axis=1); tri_high=self.triangles.max(axis=1)
        centers=self.triangles.mean(axis=1)
        padding=max(float(np.linalg.norm(tri_high.max(axis=0)-tri_low.min(axis=0)))*1e-12,1e-12)
        lows=[]; highs=[]; children=[]; spans=[]
        def build(start,end):
            node=len(lows); ids=self.order[start:end]
            lows.append(tri_low[ids].min(axis=0)-padding); highs.append(tri_high[ids].max(axis=0)+padding)
            children.append([-1,-1]); spans.append([start,end-start])
            if end-start>8:
                axis=int(np.ptp(centers[ids],axis=0).argmax())
                self.order[start:end]=ids[np.argsort(centers[ids,axis],kind="stable")]
                middle=(start+end)//2
                children[node]=[build(start,middle),build(middle,end)]
            return node
        build(0,len(triangles))
        self.lows=np.asarray(lows); self.highs=np.asarray(highs)
        self.children=np.asarray(children,dtype=np.int64); self.spans=np.asarray(spans,dtype=np.int64)

    def intersects_first(self,origins,directions):
        origins=np.asarray(origins,dtype=np.float64); directions=np.asarray(directions,dtype=np.float64)
        if origins.shape!=directions.shape or origins.ndim!=2 or origins.shape[1]!=3 or not np.isfinite(origins).all() or not np.isfinite(directions).all():
            raise ValueError("Ray arrays must be matching finite Nx3 vectors")
        if not AVAILABLE:
            raise RuntimeError("Numba CPU acceleration is unavailable")
        return _nearest(self.triangles,self.order,self.lows,self.highs,self.children,self.spans,origins,directions)


def intersector(mesh):
    if not AVAILABLE:
        return mesh.ray
    # trimesh invalidates its cache when geometry changes, preserving alignment.
    tree=mesh._cache["spatialmind_ray_bvh"]
    if tree is None:
        tree=RayBVH(mesh.triangles)
        mesh._cache["spatialmind_ray_bvh"]=tree
    return tree
