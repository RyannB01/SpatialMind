"""Optional account sessions and project roles for a PC-hosted installation."""
from __future__ import annotations
import hashlib
import hmac
import os
import secrets
import time
from contextvars import ContextVar
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

current_user=ContextVar("spatialmind_user",default="local-owner")


def password_digest(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()


class Credentials(BaseModel):
    username: str = Field(min_length=1,max_length=80)
    password: str = Field(min_length=1,max_length=256)


class ProjectInput(BaseModel):
    name: str = Field(min_length=1,max_length=120)


class MembershipInput(BaseModel):
    username: str
    role: str


def install_access(app,store):
    enabled=os.getenv("SPATIALMIND_AUTH_REQUIRED","0")=="1"
    with store.connect() as db:
        db.execute("INSERT OR IGNORE INTO memberships VALUES ('local','local-owner','owner')")

    def project_for(model_id):
        with store.connect() as db:
            row=db.execute("SELECT project_id FROM models WHERE id=?",(model_id,)).fetchone()
        return row[0] if row else "local"

    def role(project_id):
        with store.connect() as db:
            row=db.execute("SELECT role FROM memberships WHERE project_id=? AND user_id=?",(project_id,current_user.get())).fetchone()
        return row[0] if row else None

    def authorize_project(project_id,write=False,owner=False):
        found=role(project_id)
        if found is None or (write and found not in {"owner","editor"}) or (owner and found!="owner"):
            raise HTTPException(403,"Project access denied")

    def authorize_model(model_id,write=False):
        authorize_project(project_for(model_id),write=write)

    @app.middleware("http")
    async def authentication(request: Request,call_next):
        user="local-owner"
        if enabled and request.url.path not in {"/health","/auth/login"} and request.method!="OPTIONS":
            token=request.cookies.get("spatialmind_session","")
            authorization=request.headers.get("authorization","")
            if authorization.startswith("Bearer "):
                token=authorization[7:]
            with store.connect() as db:
                row=db.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires>?",(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
            if not row:
                return JSONResponse({"detail":"Sign in to access this SpatialMind installation"},status_code=401)
            user=row[0]
        context=current_user.set(user)
        try:
            # Protect geometry and legacy endpoints as well as the new workflow.
            parts=request.url.path.strip("/").split("/")
            model_id=None
            if len(parts)>1 and parts[0] in {"models","model","scene","objects","report","floor-plan"}:
                model_id=parts[1]
            if len(parts)>2 and parts[:2]==["workflow","models"]:
                model_id=parts[2]
            if model_id:
                authorize_model(model_id,write=request.method not in {"GET","HEAD","OPTIONS"})
            if request.url.path in {"/upload","/workflow/capture/rgbd"}:
                authorize_project("local",write=True)
            if request.url.path=="/reconstruct":
                authorize_model(request.query_params.get("scan_id",""),write=True)
            return await call_next(request)
        except HTTPException as error:
            return JSONResponse({"detail":error.detail},status_code=error.status_code)
        finally:
            current_user.reset(context)

    router=APIRouter()

    @router.post("/auth/login")
    def login(request: Request, credentials: Credentials, response: Response):
        with store.connect() as db:
            row=db.execute("SELECT * FROM users WHERE username=?",(credentials.username,)).fetchone()
            # Scrypt is always performed, including for an unknown username.
            salt=row["salt"] if row else "00"*16
            digest=password_digest(credentials.password,salt)
            if not row or not hmac.compare_digest(digest,row["password_hash"]):
                raise HTTPException(401,"Invalid username or password")
            token=secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES (?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),row["id"],time.time()+43200))
        response.set_cookie("spatialmind_session",token,httponly=True,samesite="strict",secure=request.url.scheme=="https",max_age=43200)
        return {"username":credentials.username,"expires_in":43200}

    @router.post("/auth/logout")
    def logout(request: Request,response: Response):
        token=request.cookies.get("spatialmind_session","")
        with store.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?",(hashlib.sha256(token.encode()).hexdigest(),))
        response.delete_cookie("spatialmind_session")
        return {"status":"signed-out"}

    @router.get("/auth/status")
    def status():
        return {"required":enabled,"user_id":current_user.get()}

    @router.get("/projects")
    def projects():
        with store.connect() as db:
            rows=db.execute("SELECT p.*,m.role FROM projects p JOIN memberships m ON p.id=m.project_id WHERE m.user_id=?",(current_user.get(),)).fetchall()
        return {"projects":[dict(row) for row in rows]}

    @router.post("/projects",status_code=201)
    def create_project(value: ProjectInput):
        project_id=str(uuid4())
        with store.connect() as db:
            db.execute("INSERT INTO projects VALUES (?,?,?)",(project_id,value.name,time.time()))
            db.execute("INSERT INTO memberships VALUES (?,?,?)",(project_id,current_user.get(),"owner"))
        return {"id":project_id,"name":value.name}

    @router.post("/projects/{project_id}/members")
    def membership(project_id: str,value: MembershipInput):
        authorize_project(project_id,owner=True)
        if value.role not in {"owner","editor","viewer"}:
            raise HTTPException(422,"Role must be owner, editor or viewer")
        with store.connect() as db:
            user=db.execute("SELECT id FROM users WHERE username=?",(value.username,)).fetchone()
            if not user:
                raise HTTPException(404,"User not found")
            if user[0]==current_user.get() and value.role!="owner":
                raise HTTPException(409,"Owner cannot demote their own membership")
            db.execute("INSERT OR REPLACE INTO memberships VALUES (?,?,?)",(project_id,user[0],value.role))
        return {"status":"updated"}

    @router.post("/projects/{project_id}/models/{model_id}")
    def move_model(project_id: str,model_id: str):
        authorize_model(model_id,write=True)
        authorize_project(project_id,write=True)
        with store.connect() as db:
            db.execute("INSERT OR REPLACE INTO models VALUES (?,?,?)",(model_id,project_id,"{}"))
        return {"status":"moved","project_id":project_id}

    app.include_router(router)
    return authorize_model,role,project_for
