"""One-hour, capture-only relay for an explicitly approved phone HTTPS tunnel.

This process binds loopback. Never tunnel the unrestricted desktop application.
"""
from __future__ import annotations
import argparse
from contextlib import asynccontextmanager
import hmac
import html
import json
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI,Request
from fastapi.responses import HTMLResponse,JSONResponse,RedirectResponse,Response

COOKIE='spatialmind_phone_capture'
MAX_BODY=501*1024*1024
SCAN_ID=re.compile(r'^[a-f0-9-]{36}$')


def create_app(token:str,upstream='http://127.0.0.1:3001',*,transport=None,lifetime_s=3600,clock=time.time):
    target=urlsplit(upstream)
    if target.scheme!='http' or target.hostname not in {'127.0.0.1','localhost','::1'} or target.path not in {'','/'}:
        raise ValueError('Phone relay upstream must be a loopback HTTP application')
    if len(token)<32:raise ValueError('Use an unpredictable capture token of at least 32 characters')
    expiry=clock()+lifetime_s;scans=set();upload_count=0

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(base_url=upstream,transport=transport,timeout=httpx.Timeout(180,connect=10),follow_redirects=False) as client:
            app.state.client=client;yield

    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

    @app.middleware('http')
    async def private_capture(request,call_next):
        if clock()>=expiry:return JSONResponse({'detail':'Phone capture link expired; create a new connection on the PC.'},status_code=410)
        if request.method=='GET' and request.url.path in {'/','/scan'} and hmac.compare_digest(request.query_params.get('key',''),token):
            response=RedirectResponse('/scan',status_code=303)
            response.set_cookie(COOKIE,token,secure=True,httponly=True,samesite='lax',max_age=max(1,int(expiry-clock())))
        elif not hmac.compare_digest(request.cookies.get(COOKIE,''),token):
            response=JSONResponse({'detail':'Open the private phone capture link provided by your PC.'},status_code=403)
        else:
            response=await call_next(request)
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Cache-Control']='no-store'
        return response

    @app.api_route('/{path:path}',methods=['GET','POST','HEAD'])
    async def capture(request:Request,path:str):
        nonlocal upload_count
        route='/'+path;method=request.method
        scan=request.query_params.get('scan_id','')
        static=route.startswith('/_next/static/') and '%' not in route and '\\' not in route and not any(p in {'.','..'} for p in route.split('/'))
        job=route.removeprefix('/api/jobs/') if route.startswith('/api/jobs/') else ''
        allowed=(method in {'GET','HEAD'} and (route in {'/scan','/favicon.ico'} or static))
        allowed|=method=='POST' and route=='/api/upload'
        allowed|=method=='POST' and route=='/api/reconstruct' and scan in scans and request.query_params.get('quality','quick') in {'quick','full'}
        allowed|=method=='GET' and job in scans
        if method=='GET' and route=='/':
            model=request.query_params.get('model','')
            if model not in scans:return RedirectResponse('/scan',status_code=303)
            return HTMLResponse('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>Scan saved · SpatialMind</title><main style="font:18px system-ui;max-width:36rem;margin:3rem auto;padding:1.5rem;background:#403631;color:#fff;border-radius:1rem">'
                '<h1>Scan saved on your PC</h1><p>Open the SpatialMind library on your computer to inspect the result and its capture quality.</p>'
                f'<p>Scan: {html.escape(model)}</p><a style="color:#eed09b" href="/scan">Record another scan</a></main>')
        if not allowed:return JSONResponse({'detail':'This phone connection only permits capture and its own upload status. Existing scans stay on the PC.'},status_code=403)
        length=request.headers.get('content-length')
        if length and (not length.isdigit() or int(length)>MAX_BODY):
            return JSONResponse({'detail':'Upload exceeds the 500 MB video limit.'},status_code=413)
        if method=='POST' and route=='/api/upload':
            if upload_count>=3:return JSONResponse({'detail':'This temporary connection has reached its three-upload-attempt limit.'},status_code=429)
            upload_count+=1
        async def body():
            count=0
            async for chunk in request.stream():
                count+=len(chunk)
                if count>MAX_BODY:raise ValueError('Upload limit exceeded')
                yield chunk
        headers={k:v for k,v in request.headers.items() if k.lower() in {'content-type','content-length','accept'}}
        params=dict(request.query_params)
        # One phone pipeline, including cached clients that still send quick.
        # Detailed reconstruction retains the real coverage/structure gates.
        if method=='POST' and route=='/api/reconstruct':params['quality']='full'
        # Never forward desktop cookies, authorization or arbitrary upstream paths.
        try:
            response=await app.state.client.request(method,route,params=params,headers=headers,content=body() if method=='POST' else None)
        except (httpx.HTTPError,ValueError):
            return JSONResponse({'detail':'The PC capture service is unavailable or the upload exceeded its limit.'},status_code=503)
        if route=='/api/upload' and response.is_success:
            try:created=response.json().get('scan_id','')
            except ValueError:created=''
            if not SCAN_ID.fullmatch(created):return JSONResponse({'detail':'Unexpected upload response from the PC.'},status_code=502)
            scans.add(created)
        if job and response.is_success:
            try:value=response.json()
            except ValueError:return JSONResponse({'detail':'Unexpected progress response.'},status_code=502)
            return JSONResponse({k:value[k] for k in ('status','progress','message') if k in value})
        return Response(response.content,status_code=response.status_code,headers={'content-type':response.headers.get('content-type','application/octet-stream')})

    return app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=3002)
    parser.add_argument('--upstream',default='http://127.0.0.1:3001')
    parser.add_argument('--connection-file',type=Path,default=Path('data/phone/capture-connection.json'))
    args=parser.parse_args();token=secrets.token_urlsafe(32)
    app=create_app(token,args.upstream)
    args.connection_file.parent.mkdir(parents=True,exist_ok=True)
    args.connection_file.write_text(json.dumps({'token':token,'port':args.port,'expires_at':time.time()+3600}),encoding='utf-8')
    print(f'Capture-only relay ready on loopback port {args.port}; private connection file: {args.connection_file}',flush=True)
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)


if __name__=='__main__':main()
