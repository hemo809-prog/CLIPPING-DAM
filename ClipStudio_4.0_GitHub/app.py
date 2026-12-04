import json, mimetypes, re, threading, uuid, webbrowser, os, sys, subprocess, shutil, signal
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from engine import atomic_json
import viral
import editor
import auth_store
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'jobs'; DATA.mkdir(exist_ok=True)
PROFILES=ROOT/'user_profiles'; PROFILES.mkdir(exist_ok=True)
JOBS={}; LOCK=threading.RLock(); WORK=threading.Lock(); ACTIVE={}
PREFIX="CLIPSTUDIO_EVENT:"
for p in DATA.glob('*/job.json'):
    try:
        j=json.loads(p.read_text(encoding='utf-8'))
        if j['status'] in ('running','cancelling','deleting'): j.update(status='paused',error='El servidor se cerró. Puedes reanudar el proyecto.')
        JOBS[j['id']]=j
    except Exception: pass

def save(j):
    with LOCK:
        p=DATA/j['id']/'job.json'; atomic_json(p,j); JOBS[j['id']]=j

def delete_files(j):
    # Called only after the worker has exited, or when no worker exists.
    folder=DATA/j['id']
    try:
        if folder.exists(): shutil.rmtree(folder)
        JOBS.pop(j['id'],None)
        return {'deleted':True,'id':j['id']}
    except OSError as e:
        j.update(status='delete_failed',stage='Eliminación incompleta',error='No se pudieron borrar todos los archivos. Cierra las vistas de vídeo y reintenta: '+str(e))
        # A partial removal may have deleted clips or even the manifest.
        j['clips']=[c for c in j['clips'] if (folder/c['file']).is_file()]
        if folder.exists(): save(j)
        return j

def finish_stop(j,task):
    ACTIVE.pop(j['id'],None)
    if task['action']=='delete':return delete_files(j)
    # Remove incomplete MP4 outputs, but keep the video, checkpoints and published clips.
    for p in (DATA/j['id']).glob('clip_*.part.mp4'):
        try:p.unlink()
        except OSError:pass
    j.update(status='cancelled',stage='Generación cancelada',error=None);save(j);return j

def stop_tree(proc):
    if proc.poll() is not None:return
    if os.name=='nt':
        result=subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode and proc.poll() is None:
            raise RuntimeError('No se pudo detener el proceso: '+result.stderr.decode(errors='replace'))
    else:
        try:os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError:pass

def request_stop(j,action):
    with LOCK:
        if JOBS.get(j['id']) is not j:return {'deleted':True,'id':j['id']}
        task=ACTIVE.get(j['id'])
        if not task:
            if action=='delete':return delete_files(j)
            if j['status']=='cancelled':return j
            raise ValueError('Este proyecto no está en proceso.')
        if task['action']=='delete' and action=='cancel':return j
        task['action']=action
        j.update(status='deleting' if action=='delete' else 'cancelling',stage='Eliminando proyecto…' if action=='delete' else 'Cancelando generación…',error=None);save(j)
        proc=task['proc']
        if proc is None:return finish_stop(j,task)
    try:stop_tree(proc)
    except Exception as e:
        with LOCK:
            if ACTIVE.get(j['id']) is task:
                j['error']='No se pudo detener todavía. Puedes reintentar: '+str(e);save(j)
    with LOCK:return JOBS.get(j['id'],{'deleted':True,'id':j['id']})

def launch(j,settings):
    jid=j['id']; task={'action':None,'proc':None}; ACTIVE[jid]=task
    def worker():
        with WORK:
            outcome=None; error=None; proc=None
            try:
                with LOCK:
                    if ACTIVE.get(jid) is not task:return
                    if task['action']:finish_stop(j,task);return
                    options={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
                    env=dict(os.environ,PYTHONUNBUFFERED='1',PYTHONIOENCODING='utf-8',CLIP_PROFILE_FILE=str(PROFILES/(str(j.get('owner_id','legacy'))+'.json')))
                    proc=subprocess.Popen([sys.executable,'-u',str(ROOT/'worker.py'),str(DATA/jid)],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=env,**options)
                    task['proc']=proc
                with proc.stdout as lines:
                    for line in lines:
                        if not line.startswith(PREFIX):
                            print(line.rstrip(),flush=True);continue
                        event=json.loads(line[len(PREFIX):]);kind=event['kind']
                        with LOCK:
                            if kind=='update' and not task['action']:
                                j.update(stage=event['stage'],progress=event['progress']);save(j)
                            elif kind=='clip':
                                clip=event['clip'];j['clips']=[c for c in j['clips'] if c['id']!=clip['id']]+[clip];save(j)
                                if clip.get('manual'):
                                    try:editor.learn(jid+':'+str(clip['id']), ' '.join(x['text'] for x in j.get('editor_request',{}).get('rows',[])),clip['duration'],1,PROFILES/(str(j.get('owner_id','legacy'))+'.json'))
                                    except Exception as e:print('No se pudo guardar preferencia:',e,flush=True)
                            elif kind=='done':outcome='done'
                            elif kind=='error':error=event['error']
                code=proc.wait()
                if code or outcome!='done':error=error or f'El proceso terminó sin completar la generación (código {code}).'
            except Exception as e:
                error=str(e)
                if proc is not None and proc.poll() is None:
                    try:stop_tree(proc)
                    except Exception:pass
                    proc.wait()
            finally:
                with LOCK:
                    if ACTIVE.get(jid) is task:
                        if task['action']:finish_stop(j,task)
                        else:
                            ACTIVE.pop(jid,None)
                            if error:j.update(status='error',error=error,stage='Error de procesamiento')
                            else:j.update(status='done',stage={'prepare':'Vídeo listo para editar','transcribe':'Subtítulos listos para editar','recommend':'Recomendaciones preparadas','export':'Clip manual exportado'}.get(j.get('editor_action'),'Clips preparados'),progress=100,error=None)
                            save(j)
    threading.Thread(target=worker,daemon=True).start()
def settings_from(d):
    def bounded(k,default,lo,hi):
        try:return max(lo,min(hi,int(d.get(k,default))))
        except (ValueError,TypeError):return default
    cam=d.get('webcam','auto')
    if cam not in ('auto','top-left','top-right','bottom-left','bottom-right','custom'):cam='auto'
    x=bounded('webcam_x',0,0,95);y=bounded('webcam_y',0,0,95)
    extra={'webcam':cam,'webcam_size':bounded('webcam_size',30,10,65),'webcam_x':x,'webcam_y':y,'webcam_w':bounded('webcam_w',30,5,100-x),'webcam_h':bounded('webcam_h',30,5,100-y),'gameplay':'crop' if d.get('gameplay')=='crop' else 'fit','proofread':d.get('proofread','yes') not in ('no',False),'censor':d.get('censor','yes') not in ('no',False)}
    return {**extra,'editing':d.get('editing') if d.get('editing') in ('dynamic','clean','original') else 'dynamic','acceleration':'cpu' if d.get('acceleration')=='cpu' else 'auto','manual_trends':str(d.get('manual_trends',''))[:1000],'count':max(1,min(8,int(d.get('count',8)))),'maxlen':max(30,min(180,int(d.get('maxlen',180)))),'layout':d.get('layout') if d.get('layout') in ('crop','fit','split') else 'fit','quality':'1080' if d.get('quality')=='1080' else '720','style':'yellow' if d.get('style')=='yellow' else 'white','model':d.get('model') if d.get('model') in ('tiny','base','small','medium') else 'small','language':d.get('language') if d.get('language') in ('es','en','ca','auto') else 'auto'}
def new_job(label,owner_id):
    id=uuid.uuid4().hex; (DATA/id).mkdir();return {'id':id,'owner_id':owner_id,'name':label,'status':'running','stage':'En cola','progress':0,'clips':[],'error':None}
class Handler(BaseHTTPRequestHandler):
    def session_token(self):
        for part in self.headers.get('Cookie','').split(';'):
            key,sep,value=part.strip().partition('=')
            if sep and key=='clip_session':return value
        return None
    def current_user(self):
        return auth_store.get_session(self.session_token())
    def owned_job(self,jid):
        with LOCK:
            j=JOBS.get(jid)
            if j and self.current_user() and j.get('owner_id')==self.current_user()['id']:return j
        return None
    def set_session_cookie(self,token):
        secure='; Secure' if self.headers.get('X-Forwarded-Proto','').lower()=='https' else ''
        self.send_header('Set-Cookie',f'clip_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={auth_store.SESSION_TTL}{secure}')
    def clear_session_cookie(self):
        self.send_header('Set-Cookie','clip_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0')
    def json(self,obj,status=200):
        payload=json.dumps(obj,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
    def file(self,p,download=False):
        if not p.is_file(): return self.json({'error':'No encontrado'},404)
        size=p.stat().st_size; start=0; end=size-1; partial=False
        r=self.headers.get('Range','');m=re.fullmatch(r'bytes=(\d+)-(\d*)',r)
        if m:
            start=int(m[1]);end=min(end,int(m[2])) if m[2] else end;partial=True
            if start>end or start>=size:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
        self.send_response(206 if partial else 200);self.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
        if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        if download:self.send_header('Content-Disposition',f'attachment; filename="{p.name}"')
        self.end_headers()
        try:
            with p.open('rb') as f:
                f.seek(start);left=end-start+1
                while left:
                    chunk=f.read(min(1024*1024,left))
                    if not chunk:break
                    self.wfile.write(chunk);left-=len(chunk)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        u=urlparse(self.path); path=u.path
        if path=='/api/auth/me':
            user=self.current_user()
            return self.json({'authenticated':bool(user),'user':user})
        if path.startswith('/api/') or path.startswith('/media/'):
            user=self.current_user()
            if not user:return self.json({'error':'Inicia sesión para continuar.'},401)
            jm=re.match(r'^/(?:api/jobs|media)/([a-f0-9]{32})(?:/|$)',path)
            if jm and not self.owned_job(jm[1]):return self.json({'error':'Proyecto no encontrado'},404)
        if path=='/':return self.file(ROOT/'static'/'index.html')
        if path in ('/style.css','/app.js','/editor.js'):return self.file(ROOT/'static'/path[1:])
        if path=='/api/jobs':
            user=self.current_user()
            with LOCK:return self.json([j for j in JOBS.values() if j.get('owner_id')==user['id']])
        m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})',path)
        if m:
            with LOCK:return self.json(JOBS[m[1]]) if m[1] in JOBS else self.json({'error':'Proyecto no encontrado'},404)
        if path=='/api/preferences':
            return self.json(editor.summary(PROFILES/(user['id']+'.json')))
        m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/editor',path)
        if m:
            with LOCK:
                j=JOBS.get(m[1]);folder=DATA/m[1]
                if not j:return self.json({'error':'Proyecto no encontrado'},404)
                try:
                    source=editor.source_for(folder,j.get('settings',{})); info=editor.read(folder/'editor_source.json',{})
                    if not info or info.get('file')!=source.name:
                        from engine import duration
                        info={'duration':duration(source),'file':source.name}
                except Exception:return self.json({'error':'El vídeo original no está disponible.'},409)
                clip_id=parse_qs(u.query).get('clip_id',[''])[0]
                draft=editor.read(folder/'editor_draft.json',None)
                if clip_id.isdigit() and 1<=int(clip_id)<=99:draft=editor.read(folder/f'editor_clip_{int(clip_id):02}.json',None)
                return self.json({'duration':info['duration'],'draft':draft,'recommendations':editor.read(folder/'editor_recommendations.json',editor.read(folder/'clip_plan.json',[])), 'preferences':editor.summary(PROFILES/(self.current_user()['id']+'.json'))})
        m=re.fullmatch(r'/media/([a-f0-9]{32})/source',path)
        if m:
            with LOCK:
                j=JOBS.get(m[1])
                if not j:return self.json({'error':'Proyecto no encontrado'},404)
                try:p=editor.source_for(DATA/m[1],j.get('settings',{}))
                except Exception:return self.json({'error':'Vídeo no disponible'},404)
            return self.file(p)
        m=re.fullmatch(r'/media/([a-f0-9]{32})/(clip_\d{2}\.(?:mp4|ass))',path)
        if m:return self.file(DATA/m[1]/m[2],download='download' in parse_qs(u.query))
        return self.json({'error':'No encontrado'},404)
    def do_POST(self):
        u=urlparse(self.path); q={k:v[0] for k,v in parse_qs(u.query).items()}; n=int(self.headers.get('Content-Length','0'))
        origin=self.headers.get('Origin'); host=self.headers.get('Host')
        if origin and urlparse(origin).netloc!=host:return self.json({'error':'Origen no permitido'},403)
        if u.path in ('/api/auth/register','/api/auth/login'):
            if n>8192:return self.json({'error':'Petición demasiado grande.'},413)
            try:d=json.loads(self.rfile.read(n) or b'{}')
            except Exception:return self.json({'error':'Datos de acceso no válidos.'},400)
            try:
                user=(auth_store.register(d.get('username'),d.get('password'),d.get('invite_code'))
                      if u.path.endswith('/register') else auth_store.login(d.get('username'),d.get('password')))
                if not user:return self.json({'error':'Usuario o contraseña incorrectos.'},401)
                token=auth_store.create_session(user)
                self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
                payload=json.dumps({'authenticated':True,'user':user},ensure_ascii=False).encode()
                self.send_header('Content-Length',str(len(payload)));self.set_session_cookie(token);self.end_headers();self.wfile.write(payload);return
            except ValueError as e:return self.json({'error':str(e)},400)
        if u.path=='/api/auth/logout':
            auth_store.delete_session(self.session_token())
            payload=b'{"authenticated":false}'
            self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(payload)));self.clear_session_cookie();self.end_headers();self.wfile.write(payload);return
        user=self.current_user()
        if not user:return self.json({'error':'Inicia sesión para continuar.'},401)
        jm=re.match(r'^/(?:api/jobs|media)/([a-f0-9]{32})(?:/|$)',u.path)
        if jm and not self.owned_job(jm[1]):return self.json({'error':'Proyecto no encontrado'},404)
        # Reject cross-site submissions; the app is intended for local use only.
        origin=self.headers.get('Origin'); host=self.headers.get('Host')
        if origin and urlparse(origin).netloc!=host:return self.json({'error':'Origen no permitido'},403)
        try:
            if u.path=='/api/jobs':
                if n>65536:return self.json({'error':'Petición demasiado grande'},413)
                d=json.loads(self.rfile.read(n)); url=d.get('url','').strip(); p=urlparse(url)
                if p.scheme not in ('http','https') or p.hostname not in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be') or p.username or p.password:return self.json({'error':'Introduce una URL válida de YouTube.'},400)
                if not d.get('authorized'):return self.json({'error':'Confirma que tienes autorización.'},400)
                s=settings_from(d);s['url']=url;j=new_job(url,user['id']);j['settings']=s
                if d.get('workflow')=='manual':j['editor_action']='prepare'
                with LOCK:save(j);launch(j,s)
                return self.json(j,201)
            if u.path=='/api/upload':
                if q.get('authorized')!='true':return self.json({'error':'Confirma que tienes autorización.'},400)
                if not 0<n<=25*1024**3:return self.json({'error':'El archivo debe pesar entre 1 byte y 25 GB.'},400)
                name=Path(q.get('filename','video.mp4')).name;ext=Path(name).suffix.lower()
                if ext not in ('.mp4','.mov','.mkv','.webm','.m4v','.avi'):return self.json({'error':'Formato de archivo no admitido.'},400)
                s=settings_from(q);j=new_job(name,user['id']);s['source']='upload'+ext
                with (DATA/j['id']/s['source']).open('wb') as f:
                    left=n
                    while left:
                        chunk=self.rfile.read(min(left,1024*1024))
                        if not chunk:raise RuntimeError('Carga interrumpida')
                        f.write(chunk);left-=len(chunk)
                j['settings']=s
                if q.get('workflow')=='manual':j['editor_action']='prepare'
                with LOCK:save(j);launch(j,s)
                return self.json(j,201)
            m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/editor/(transcribe|recommend|export|draft|feedback)',u.path)
            if m and n<=1000000:
                d=json.loads(self.rfile.read(n) or b'{}'); jid,action=m.groups()
                with LOCK:
                    j=JOBS[jid];folder=DATA/jid
                    if action=='feedback':
                        vote=int(d['vote'])
                        if vote not in (-1,0,1):raise ValueError('Valoración inválida')
                        if 'clip_id' in d:
                            c=next(x for x in j['clips'] if x['id']==int(d['clip_id']));a,b=c['start'],c['end'];key=jid+':'+str(c['id']);text=c.get('excerpt','')
                            plan=editor.read(folder/'clip_plan.json',[])
                            if c.get('manual'):
                                saved=editor.read(folder/f"editor_clip_{c['id']:02}.json",{});text=' '.join(r['text'] for r in saved.get('rows',[])) or text
                            elif 0<c['id']<=len(plan):text=plan[c['id']-1]['text']
                        else:
                            items=editor.read(folder/'editor_recommendations.json',editor.read(folder/'clip_plan.json',[]));c=items[int(d['index'])];a,b=c['start'],c['end'];key=f'{jid}:rec:{a:.3f}:{b:.3f}';text=c['text']
                        editor.learn(key,text,b-a,vote,PROFILES/(self.current_user()['id']+'.json'));return self.json(editor.summary(PROFILES/(self.current_user()['id']+'.json')))
                    if jid in ACTIVE:return self.json({'error':'Cancela o termina el proceso actual antes de editar.'},409)
                    from engine import duration
                    source=editor.source_for(folder,j.get('settings',{}));total=duration(source)
                    if action!='recommend':
                        a,b=editor.bounds(d,total);d.update(start=a,end=b)
                    if action in ('draft','export'):
                        rows=editor.validate_rows(d.get('rows',[]),a,b);d['rows']=rows;d['title']=str(d.get('title',''))[:150];d['lang']=d.get('lang') if d.get('lang') in ('es','en','ca') else 'es'
                        atomic_json(folder/'editor_draft.json',d)
                        if action=='draft':return self.json({'saved':True})
                        if not d['title'].strip():raise ValueError('Escribe un título.')
                        d['export_index']=max([c['id'] for c in j['clips']]+[0])+1
                    j.update(editor_action=action,editor_request=d,status='running',stage='En cola · editor',progress=0,error=None);save(j);launch(j,j['settings']);return self.json(j)
            m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/(cancel|delete)',u.path)
            if m and n<65536:
                d=json.loads(self.rfile.read(n) or b'{}')
                with LOCK:
                    j=JOBS.get(m[1])
                    if j is None:return self.json({'error':'Proyecto no encontrado'},404)
                    if m[2]=='delete' and d.get('confirm') is not True:return self.json({'error':'Confirma la eliminación.'},400)
                return self.json(request_stop(j,m[2]))
            m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/resume',u.path)
            if m and n<65536:
                d=json.loads(self.rfile.read(n) or b'{}')
                with LOCK:
                    j=JOBS[m[1]]
                    if j['status'] not in ('paused','error','cancelled') or j['id'] in ACTIVE:return self.json({'error':'El proyecto ya está activo o terminado.'},409)
                    folder=DATA/j['id']
                    s=j.get('settings')
                    if not s:
                        if j['clips']:return self.json({'error':'Este proyecto antiguo ya tiene clips y no guarda su configuración. Conserva sus clips y crea un proyecto nuevo.'},409)
                        s=settings_from(d)
                        if j['name'].startswith(('https://','http://')):s['url']=j['name']
                        else:
                            uploads=list(folder.glob('upload.*'))
                            if not uploads:return self.json({'error':'No se encuentra el archivo original.'},400)
                            s['source']=uploads[0].name
                    if j['progress']>=12 and s.get('url') and not (folder/'source_ready.json').exists():
                        sources=[p for p in folder.glob('source.*') if p.suffix.lower() in ('.mp4','.webm','.mkv','.mov','.m4v') and p.stem=='source']
                        if len(sources)==1:atomic_json(folder/'source_ready.json',{'file':sources[0].name})
                    j.update(settings=s,status='running',error=None,stage='Reanudando proyecto');save(j);launch(j,s)
                return self.json(j,200)
            m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/hashtags',u.path)
            if m and n<65536:
                d=json.loads(self.rfile.read(n) or b'{}'); jid=m[1]; folder=DATA/jid
                with LOCK:
                    j=JOBS[jid]; c=next(c for c in j['clips'] if c['id']==int(d['id'])); original=dict(c)
                plan=folder/'clip_plan.json'; transcript=folder/'transcript.json'
                data={'text':original.get('excerpt',''),'title':original['title'],'lang':'es'}
                if original.get('manual'):
                    data['text']=original.get('excerpt','')
                elif plan.exists():
                    entries=json.loads(plan.read_text(encoding='utf-8')); ix=int(d['id'])-1
                    if 0<=ix<len(entries):data.update(entries[ix])
                elif transcript.exists():
                    segs=json.loads(transcript.read_text(encoding='utf-8')); data['text']=' '.join(x['text'] for x in segs if x['start']<original['end'] and x['end']>original['start'])
                data['title']=original['title']; data.setdefault('kind','Conversación destacada')
                snap=viral.trends(); result=viral.metadata(data,snap,str(d.get('manual_trends',''))[:1000])
                with LOCK:
                    if JOBS.get(jid) is not j or j['status']=='deleting':return self.json({'error':'Proyecto eliminado o en eliminación'},409)
                    c=next(c for c in j['clips'] if c['id']==int(d['id']));c['viral']=result;save(j)
                return self.json(c)
            m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/title',u.path)
            if m and n<65536:
                d=json.loads(self.rfile.read(n)); title=str(d['title']).strip()[:150]
                if not title:return self.json({'error':'Título vacío'},400)
                with LOCK:
                    j=JOBS[m[1]]; c=next(c for c in j['clips'] if c['id']==int(d['id']));c['title']=title;save(j)
                return self.json(c)
            return self.json({'error':'No encontrado'},404)
        except Exception as e:return self.json({'error':str(e)},400)
if __name__=='__main__':
    port=int(os.environ.get('PORT',os.environ.get('CLIP_PORT','8765')));url=f'http://127.0.0.1:{port}'
    print('ClipStudio disponible en '+url,flush=True)
    if os.environ.get('CLIP_NO_BROWSER')!='1':threading.Timer(.8,lambda:webbrowser.open(url)).start()
    host=os.environ.get('CLIP_HOST','127.0.0.1')
    server=ThreadingHTTPServer((host,port),Handler)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        server.server_close()
        with LOCK: procs=[t['proc'] for t in ACTIVE.values() if t['proc'] is not None]
        for proc in procs:
            try:stop_tree(proc)
            except Exception as e:print('No se pudo detener un proceso al cerrar:',e,flush=True)
