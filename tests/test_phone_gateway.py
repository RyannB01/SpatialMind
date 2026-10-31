import httpx
from fastapi.testclient import TestClient
from backend.app.phone_gateway import create_app,COOKIE

TOKEN='a-private-test-token-that-is-long-enough-for-the-capture-relay'
NEW='11111111-1111-4111-8111-111111111111'
OLD='22222222-2222-4222-8222-222222222222'


def fixture(clock=lambda:0):
    seen=[]
    def backend(request):
        seen.append((request.method,request.url.path))
        assert 'authorization' not in request.headers and COOKIE not in request.headers.get('cookie','')
        if request.url.path=='/api/upload':return httpx.Response(200,json={'scan_id':NEW})
        if request.url.path.startswith('/api/jobs/'):return httpx.Response(200,json={'status':'complete','progress':100,'message':'Ready','model_url':'/private/model.glb'})
        return httpx.Response(200,text='capture page',headers={'content-type':'text/html'})
    return create_app(TOKEN,transport=httpx.MockTransport(backend),clock=clock),seen


def test_phone_link_requires_token_and_does_not_expose_saved_data():
    app,seen=fixture()
    with TestClient(app,base_url='https://phone.test') as c:
        assert c.get('/scan').status_code==403
        r=c.get('/scan?key='+TOKEN,follow_redirects=False)
        assert r.status_code==303 and 'HttpOnly' in r.headers['set-cookie'] and 'Secure' in r.headers['set-cookie']
        assert r.headers['referrer-policy']=='no-referrer'
        assert c.get('/scan').status_code==200
        for path in ['/library','/api/library','/api/workflow/models/'+OLD,'/api/models/'+OLD+'/model.glb','/api/jobs/'+OLD,'/_next/static/../../api/library']:
            assert c.get(path).status_code==403
        assert c.post('/api/reconstruct?scan_id='+OLD).status_code==403
        assert seen==[('GET','/scan')]


def test_upload_registers_only_new_job_and_completion_stays_capture_only():
    app,seen=fixture()
    with TestClient(app,base_url='https://phone.test') as c:
        c.get('/scan?key='+TOKEN)
        assert c.get('/_next/static/chunks/app/scan/page-test.js').status_code==200
        assert c.post('/api/upload',content=b'example',headers={'content-type':'video/webm'}).status_code==200
        assert c.post('/api/reconstruct?scan_id='+NEW+'&quality=full').status_code==200
        assert c.get('/api/jobs/'+NEW).json()=={'status':'complete','progress':100,'message':'Ready'}
        assert 'Scan saved on your PC' in c.get('/?model='+NEW).text
        assert c.get('/api/models/'+NEW+'/model.glb').status_code==403
        assert c.post('/api/reconstruct?scan_id='+NEW+'&quality=arbitrary').status_code==403
        assert c.post('/api/upload',content=b'2').status_code==200
        assert c.post('/api/upload',content=b'3').status_code==200
        assert c.post('/api/upload',content=b'4').status_code==429


def test_expired_capture_link_stops_before_proxying():
    now=[0];app,seen=fixture(clock=lambda:now[0])
    with TestClient(app,base_url='https://phone.test') as c:
        c.get('/scan?key='+TOKEN,follow_redirects=False);now[0]=3601
        assert c.get('/scan').status_code==410 and c.get('/scan?key='+TOKEN).status_code==410
        assert not seen


def test_phone_reconstruction_always_uses_single_detailed_pipeline():
    qualities=[]
    def backend(request):
        if request.url.path=='/api/upload':return httpx.Response(200,json={'scan_id':NEW})
        if request.url.path=='/api/reconstruct':qualities.append(request.url.params.get('quality'))
        return httpx.Response(200,text='ok')
    app=create_app(TOKEN,transport=httpx.MockTransport(backend),clock=lambda:0)
    with TestClient(app,base_url='https://phone.test') as c:
        c.get('/scan?key='+TOKEN)
        c.post('/api/upload',content=b'video')
        for quality in ('','&quality=quick','&quality=full'):
            assert c.post('/api/reconstruct?scan_id='+NEW+quality).status_code==200
    assert qualities==['full','full','full']
