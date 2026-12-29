"""Official Sign in with ChatGPT for local OSS apps. No tokens in app state/UI."""
import base64, hashlib, json, os, re, secrets, threading, time, uuid, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from secure_key import remember_key, load_key

AUTH='https://auth.openai.com'
RESOURCE='https://api.openai.com/v1'
TOKEN_URL=AUTH+'/api/accounts/oauth/token'
SCOPE='openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
USAGE='chatgpt.tokens.use.direct'
APP='Flyz PoE2 Companion'
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def request(url,body=None,token=None,form=False,stream=False):
    headers={'Accept':'text/event-stream' if stream else 'application/json'}
    if token: headers['Authorization']='Bearer '+token
    if body is not None:
        headers['Content-Type']='application/x-www-form-urlencoded' if form else 'application/json'
        body=(urlencode(body) if form else json.dumps(body)).encode()
    try:
        r=build_opener(NoRedirect).open(Request(url,body,headers),timeout=100)
        if stream:return r
        with r:
            raw=r.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('ChatGPT response too large.')
            return json.loads(raw) if raw else {}
    except HTTPError as e:
        raise ValueError('ChatGPT HTTP '+str(e.code)+'. Check connection, plan access or usage limits.') from None
    except (OSError,ValueError) as e:
        if isinstance(e,ValueError) and str(e).startswith('ChatGPT'):raise
        raise ValueError('ChatGPT connection failed. Check internet or reconnect.') from None

def discovery():
    obj=request(AUTH+'/.well-known/openid-configuration')
    if obj.get('issuer')!=AUTH:raise ValueError('Unexpected OAuth issuer.')
    return obj

def trusted_auth_url(url):
    p=urlsplit(str(url))
    if p.scheme!='https' or p.netloc!='auth.openai.com' or p.fragment or p.username or p.password:
        raise ValueError('Untrusted OpenAI discovery endpoint.')
    return url

def jwt_ready():
    try:
        import jwt
        from jwt.algorithms import RSAAlgorithm
        import cryptography
        return hasattr(jwt,'decode') and bool(RSAAlgorithm)
    except ImportError:return False

def verify_id(raw,client,nonce):
    if not jwt_ready():raise ValueError('Install ChatGPT OAuth dependencies first (PyJWT[crypto]).')
    import jwt
    from jwt.algorithms import RSAAlgorithm
    try:
        meta=discovery(); jwks=request(trusted_auth_url(meta['jwks_uri']))
        header=jwt.get_unverified_header(raw)
        if header.get('alg')!='RS256':raise ValueError('Unsupported signing algorithm.')
        keys=[k for k in jwks['keys'] if k.get('kid')==header.get('kid') and k.get('kty')=='RSA' and k.get('use','sig')=='sig']
        if len(keys)!=1:raise ValueError('Signing key not found.')
        claims=jwt.decode(raw,RSAAlgorithm.from_jwk(json.dumps(keys[0])),algorithms=['RS256'],audience=client,issuer=AUTH,options={'require':['exp','iss','aud','sub','nonce']})
        if not isinstance(claims['sub'],str) or not claims['sub'] or not secrets.compare_digest(str(claims['nonce']),nonce):raise ValueError('Identity mismatch.')
        if claims.get('azp',client)!=client:raise ValueError('Authorized party mismatch.')
        return claims
    except Exception:raise ValueError('ChatGPT identity could not be verified. Sign in again.') from None

def b64url(data):return base64.urlsafe_b64encode(data).decode().rstrip('=')
def atomic(path,content):
    tmp=path.with_suffix('.tmp')
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w',encoding='utf8') as f:f.write(content)
    os.replace(tmp,path)
    if os.name!='nt':os.chmod(path,0o600)

def scope_set(response,old=None):
    val=response.get('scope')
    if isinstance(val,str):return sorted(set(val.split()))
    return list(old or [])

def token_fields(response,old=None):
    old=old or {}
    token=response.get('access_token')
    if not isinstance(token,str) or not token or str(response.get('token_type','Bearer')).lower()!='bearer':
        raise ValueError('Invalid ChatGPT token response.')
    expiry=response.get('expires_in')
    if not isinstance(expiry,(float,int)) or not 0<expiry<=86400000:raise ValueError('Invalid ChatGPT token expiry.')
    return {'access_token':token,'refresh_token':response.get('refresh_token',old.get('refresh_token','')),
            'id_token':response.get('id_token',old.get('id_token','')),'expiry':time.time()+expiry,
            'scopes':scope_set(response,old.get('scopes'))}

def parse_sse(lines):
    chunks=[]; completed=False; size=0
    for line in lines:
        if isinstance(line,bytes):line=line.decode('utf8')
        if not line.startswith('data:'):continue
        payload=line[5:].strip()
        if not payload or payload=='[DONE]':continue
        evt=json.loads(payload); kind=evt.get('type')
        if kind=='response.output_text.delta':
            delta=evt.get('delta','')
            if not isinstance(delta,str):raise ValueError('Invalid ChatGPT stream.')
            size+=len(delta)
            if size>2_000_000:raise ValueError('ChatGPT response too large.')
            chunks.append(delta)
        elif kind in ('response.failed','response.incomplete','error'):
            code=evt.get('response',{}).get('error') or {}
            if isinstance(code,dict) and str(code.get('code','')).startswith('subscription_sharing_usage'):
                raise ValueError('ChatGPT plan usage unavailable or exhausted. Local loot analysis remains available.')
            raise ValueError('ChatGPT response did not complete.')
        elif kind=='response.completed':completed=True;break
    if not completed:raise ValueError('ChatGPT response interrupted.')
    try:return json.loads(''.join(chunks).strip())
    except ValueError:raise ValueError('ChatGPT did not return valid JSON.') from None

class ChatGPT:
    def __init__(self,data):
        self.data=Path(data);self.path=self.data/('chatgpt-auth.dpapi' if os.name=='nt' else 'chatgpt-auth.json')
        self.hostfile=self.data/'chatgpt-host.json';self.lock=threading.RLock();self.accounts={};self.pending=False;self.notice=''; self.models_by_account={}
        try:
            raw=load_key(self.path) if os.name=='nt' else (self.path.read_text() if self.path.exists() else '')
            if raw:self.accounts=json.loads(raw)
        except Exception:self.notice='Saved ChatGPT connection could not be opened.'
    def save(self):
        raw=json.dumps(self.accounts,ensure_ascii=False)
        if os.name=='nt':remember_key(self.path,raw)
        else:atomic(self.path,raw)
    def host(self):
        if self.hostfile.exists():return json.loads(self.hostfile.read_text())['host_id']
        host='urn:uuid:'+str(uuid.uuid4());atomic(self.hostfile,json.dumps({'host_id':host}));return host
    def status(self):
        with self.lock:
            return {'ready':jwt_ready(),'pending':self.pending,'notice':self.notice,
                    'accounts':[{'id':k,'email':v.get('email','ChatGPT'),'connected':bool(v.get('access_token') and (v.get('expiry',0)>time.time() or v.get('refresh_token'))),'plan':USAGE in v.get('scopes',[])} for k,v in self.accounts.items()]}
    def start(self,account=None):
        if not jwt_ready():raise ValueError('Install ChatGPT OAuth dependencies first (Install-ChatGPT.bat).')
        with self.lock:
            if self.pending:raise ValueError('ChatGPT sign-in already in progress.')
            if account and account not in self.accounts:raise ValueError('Unknown ChatGPT account.')
            previous=dict(self.accounts.get(account,{}));requested=previous.get('client_id','dynamic_agent_client')
            state=secrets.token_urlsafe(32);nonce=secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48)
            result={}; manager=self
            class Callback(BaseHTTPRequestHandler):
                def log_message(self,*args):pass
                def do_GET(self):
                    u=urlsplit(self.path)
                    q=parse_qs(u.query)
                    if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}' or u.path!='/auth/callback' or not secrets.compare_digest(q.get('state',[''])[0],state):
                        self.send_error(400);return
                    if result:self.send_error(409);return
                    result.update({k:v[0] for k,v in q.items()})
                    self.send_response(200);self.send_header('Content-Type','text/plain; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers()
                    self.wfile.write(b'Authorization received. Return to Flyz PoE2 Companion.')
            server=HTTPServer(('127.0.0.1',0),Callback);server.timeout=1
            uri=f'http://127.0.0.1:{server.server_port}/auth/callback'
            args={'client_id':requested,'ext_agent_host_id':self.host(),'response_type':'code','redirect_uri':uri,'scope':SCOPE,'resource':RESOURCE,'state':state,'nonce':nonce,'code_challenge_method':'S256','code_challenge':b64url(hashlib.sha256(verifier.encode()).digest())}
            if not account:args['agent_name_hint']=APP
            elif previous.get('id_token'):args['id_token_hint']=previous['id_token']
            self.pending=True;self.notice='Waiting for browser authorization…'
            def finish():
                try:
                    deadline=time.monotonic()+180
                    while not result and time.monotonic()<deadline:server.handle_request()
                    if not result or 'error' in result or not result.get('code'):raise ValueError('ChatGPT sign-in cancelled or expired.')
                    issued=result.get('client_id',requested)
                    if issued=='dynamic_agent_client' or not re.fullmatch(r'[A-Za-z0-9_.-]{1,256}',issued) or (account and issued!=requested):raise ValueError('Invalid OAuth client registration.')
                    # Retain issued client after unsuccessful exchange without making it active.
                    key=account or uuid.uuid4().hex
                    with manager.lock:
                        if not account:manager.accounts[key]={'client_id':issued,'email':'Registration pending'};manager.save()
                    response=request(TOKEN_URL,{'grant_type':'authorization_code','client_id':issued,'code':result['code'],'code_verifier':verifier,'redirect_uri':uri,'resource':RESOURCE},form=True)
                    claims=verify_id(response.get('id_token',''),issued,nonce)
                    if previous.get('subject') and previous['subject']!=claims['sub']:raise ValueError('ChatGPT account identity changed.')
                    fields=token_fields(response)
                    with manager.lock:
                        manager.accounts[key]={'client_id':issued,'email':str(claims.get('email') or claims.get('name') or 'ChatGPT')[:200],'subject':claims['sub'],**fields};manager.models_by_account.pop(key,None);manager.save()
                        manager.notice='Connected. Choose this account and fetch models.' if USAGE in fields['scopes'] else 'Connected, but ChatGPT plan usage was not granted.'
                except Exception as e:
                    with manager.lock:manager.notice=str(e) if isinstance(e,ValueError) else 'ChatGPT sign-in failed.'
                finally:
                    server.server_close()
                    with manager.lock:manager.pending=False
            threading.Thread(target=finish,daemon=True).start()
            webbrowser.open(AUTH+'/api/accounts/authorize?'+urlencode(args))
    def connected(self,account):
        with self.lock:
            a=self.accounts.get(account,{})
            return bool(a.get('access_token') and USAGE in a.get('scopes',[]) and (a.get('expiry',0)>time.time() or a.get('refresh_token')))
    def access(self,account):
        with self.lock:
            a=self.accounts.get(account,{})
            if not self.connected(account):raise ValueError('Connect ChatGPT and grant plan usage first.')
            if a['expiry']<time.time()+60:
                if not a.get('refresh_token'):raise ValueError('ChatGPT session expired; reconnect.')
                res=request(TOKEN_URL,{'grant_type':'refresh_token','client_id':a['client_id'],'refresh_token':a['refresh_token'],'resource':RESOURCE},form=True)
                fields=token_fields(res,a)
                # Keep previously verified ID token for hint rather than accepting an unverified refresh ID token.
                fields['id_token']=a.get('id_token','')
                a.update(fields);self.save()
            if USAGE not in a['scopes']:raise ValueError('ChatGPT plan permission revoked.')
            return a['access_token']
    def models(self,account):
        payload=request(RESOURCE+'/models',token=self.access(account))
        choices=[{'slug':m['slug'],'name':str(m.get('display_name') or m['slug'])} for m in payload.get('models',[]) if m.get('visibility')=='list' and isinstance(m.get('slug'),str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',m['slug'])]
        with self.lock:self.models_by_account[account]=choices
        return choices
    def complete(self,account,model,prompt,image=None,effort=None):
        token=self.access(account)
        content=[{'type':'input_text','text':prompt+'\nReturn only valid JSON, without Markdown fences.'}]
        for im in (image if isinstance(image,list) else [image] if image else []):
            if im.get('mime') not in ('image/png','image/jpeg','image/webp'):raise ValueError('ChatGPT supports image inputs here, not video. Use Gemini for video.')
            content.append({'type':'input_image','image_url':'data:'+im['mime']+';base64,'+im['data']})
        body={'model':model,'input':[{'role':'user','content':content}],'store':False,'stream':True}
        if effort:
            if effort not in ('minimal','low','medium','high','xhigh','max'):raise ValueError('Invalid reasoning effort.')
            body['reasoning']={'effort':effort}
        with request(RESOURCE+'/responses',body,token=token,stream=True) as resp:return parse_sse(resp)
    def signout(self,account):
        with self.lock:
            if self.pending:raise ValueError('Wait for sign-in to finish.')
            a=self.accounts.get(account)
            if not a:raise ValueError('Unknown ChatGPT account.')
            confirmed=True
            if a.get('refresh_token'):
                try:
                    url=trusted_auth_url(discovery()['revocation_endpoint'])
                    request(url,{'token':a['refresh_token'],'token_type_hint':'refresh_token','client_id':a['client_id']},form=True)
                except Exception:confirmed=False
            a.update(access_token='',refresh_token='',id_token='',expiry=0,scopes=[]);self.models_by_account.pop(account,None);self.save()
            self.notice='Signed out.' if confirmed else 'Signed out locally; remote revocation not confirmed. Disconnect this app in ChatGPT Settings.'
