"""Local, permission-based clipping pipeline."""
import collections, json, math, os, re, shutil, subprocess, sys, urllib.request, textwrap, tempfile
from pathlib import Path
import viral
import framing
from subtitle_review import review

FFMPEG = shutil.which('ffmpeg') or 'ffmpeg'
FFPROBE = shutil.which('ffprobe') or 'ffprobe'
STOP = set('que de la el los las un una unos unas y o en es por para con se al del lo le me te si no yo tu su mi como muy más mas esto eso esta este hay son ser estoy está están pero porque pues aquí ahí allí entonces a ya ha he han qué todo todos nada the a an and or of to in is it you i we they that this for on with are be was were'.split())
HOOK = re.compile(r'\b(increíble|literalmente|brutal|locura|sorpresa|imposible|flip|increible|ojo|escucha|problema|mentira|verdad|nunca|siempre|error|imagina|importante|atención|atencion|mejor|peor|wow|what|crazy|insane|never|amazing|actually|secret|biggest|mistake)\w*\b',re.I)

def run(cmd, cwd=None):
    p=subprocess.run(cmd,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
    if p.returncode: raise RuntimeError((p.stderr or p.stdout or 'Error de proceso')[-3500:])
    return p.stdout

def duration(path):
    return float(run([FFPROBE,'-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)]).strip())

def download(url, folder):
    # Downloads only completed videos that the user is authorized to process.
    # Cookies are supplied by the operator through a secret environment variable
    # or a mounted file; never commit them to the repository or print their contents.
    cookie_path = os.environ.get('CLIP_YOUTUBE_COOKIES_FILE', '').strip()
    temporary_cookie = None
    cookie_text = os.environ.get('CLIP_YOUTUBE_COOKIES', '')
    if not cookie_path and cookie_text.strip():
        handle = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\\n',
                                             prefix='clip-youtube-', suffix='.cookies',
                                             delete=False)
        try:
            os.chmod(handle.name, 0o600)
            handle.write(cookie_text)
            handle.flush()
            temporary_cookie = handle.name
            cookie_path = temporary_cookie
        finally:
            handle.close()
    command = [sys.executable,'-m','yt_dlp','--no-playlist','--no-progress',
               '--match-filters','!is_live & !is_upcoming',
               '-f','bv*[height<=1080]+ba/b[height<=1080]/b',
               '--merge-output-format','mp4',
               '-o',str(folder/'source.%(ext)s')]
    if cookie_path:
        if not Path(cookie_path).is_file():
            raise RuntimeError('No se encuentra el archivo de cookies configurado en CLIP_YOUTUBE_COOKIES_FILE.')
        command.extend(['--cookies', cookie_path])
    command.append(url)
    try:
        run(command)
    finally:
        if temporary_cookie:
            try:
                Path(temporary_cookie).unlink(missing_ok=True)
            except OSError:
                pass
    matches=[p for p in folder.glob('source.*') if p.suffix.lower() in ('.mp4','.webm','.mkv','.mov','.m4v')]
    if not matches: raise RuntimeError('No se ha encontrado un vídeo descargable. Comprueba que el directo haya terminado y que tengas acceso autorizado.')
    return matches[0]

def atomic_json(path, value):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    os.replace(tmp,path)

def model_file(model_name):
    root=Path(__file__).resolve().parent/'models';root.mkdir(exist_ok=True)
    name=f'ggml-{model_name}.bin'; target=root/name
    if target.is_file() and target.stat().st_size>20_000_000:return target
    tmp=target.with_suffix('.part')
    try:
        previous=Path.home()/name
        if previous.is_file() and previous.stat().st_size>20_000_000:
            shutil.copyfile(previous,tmp)
        else:
            url='https://huggingface.co/ggerganov/whisper.cpp/resolve/main/'+name
            with urllib.request.urlopen(url,timeout=60) as response,tmp.open('wb') as out:
                shutil.copyfileobj(response,out,1024*1024)
        if tmp.stat().st_size<20_000_000:raise RuntimeError('Modelo de voz incompleto')
        os.replace(tmp,target)
    finally:tmp.unlink(missing_ok=True)
    return target

def parse_whisper_json(path,start,end):
    batch=[]; langs=collections.Counter()
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():continue
        row=json.loads(line); text=' '.join(row['text'].split())
        a=max(start,start+float(row['start'])/1000);b=min(end,start+float(row['end'])/1000)
        if not text or b<=a:continue
        if re.fullmatch(r'[\[\(][^\]\)]*[\]\)]',text):continue
        batch.append({'start':a,'end':b,'text':text,'words':[]})
        lang=row.get('language')
        if lang and lang!='unknown':langs[lang]+=b-a
    return batch,langs.most_common(1)[0][0] if langs else None

def transcribe(source, folder, update, model_name, language, total, acceleration='auto'):
    checkpoint=folder/'transcript_checkpoint.json'
    signature={'file':source.name,'size':source.stat().st_size,'mtime':source.stat().st_mtime_ns,'model':model_name,'language':language}
    state={'signature':signature,'next':0,'lang':None,'segments':[]}
    if checkpoint.exists():
        cached=json.loads(checkpoint.read_text(encoding='utf-8'))
        if cached.get('signature')==signature:state=cached
    if state['next']>=total:return state['segments'],state['lang'] or (language if language!='auto' else 'es')
    fast=acceleration!='cpu'; model=None; ggml=None
    if fast:
        try:
            filters=run([FFMPEG,'-hide_banner','-filters'])
            if not re.search(r'\bwhisper\b',filters):raise RuntimeError('FFmpeg no incluye Whisper')
            update('Preparando modelo Whisper.cpp (primera vez: descarga)',12)
            ggml=model_file(model_name)
        except Exception as e:
            print('Whisper acelerado no disponible:',e,flush=True);fast=False
    audio=folder/'audio_chunk.wav'; result=folder/'whisper_chunk.jsonl'
    while state['next']<total:
        start=state['next']; end=min(total,start+120 if fast else start+300)
        progress=15+int(38*start/max(total,1))
        update(('Transcribiendo · Whisper.cpp (GPU solicitada)' if fast else 'Transcribiendo · CPU'),progress)
        run([FFMPEG,'-hide_banner','-loglevel','error','-y','-ss',str(start),'-i',str(source),'-t',str(end-start),'-vn','-ac','1','-ar','16000',str(audio)])
        batch=[]; detected=None
        if fast:
            try:
                result.unlink(missing_ok=True)
                relative=Path(os.path.relpath(ggml,folder)).as_posix()
                lang=(state['lang'] or 'auto') if language=='auto' else language
                if not re.fullmatch('[a-z]+',lang):lang='auto'
                filt=f'whisper=model={relative}:language={lang}:use_gpu=true:queue=30:max_len=38:destination={result.name}:format=json'
                run([FFMPEG,'-hide_banner','-loglevel','error','-i',audio.name,'-af',filt,'-f','null','-'],cwd=folder)
                if not result.exists():raise RuntimeError('Whisper no creó la transcripción')
                batch,detected=parse_whisper_json(result,start,end)
                if not batch:
                    # No speech is possible; use CPU on this chunk to avoid silently missing speech.
                    print('Whisper.cpp sin segmentos; comprobando este bloque con CPU',flush=True)
            except Exception as e:
                print('Whisper.cpp falló; usando CPU:',e,flush=True);fast=False
        if not fast or not batch:
            if model is None:
                from faster_whisper import WhisperModel
                model=WhisperModel(model_name,device='cpu',compute_type='int8')
            segments,info=model.transcribe(str(audio),language=(state['lang'] if language=='auto' else language),word_timestamps=True,vad_filter=True,beam_size=3)
            for seg in segments:
                if not seg.text.strip():continue
                batch.append({'start':start+seg.start,'end':min(end,start+seg.end),'text':seg.text.strip(),'words':[{'start':None if w.start is None else start+w.start,'end':None if w.end is None else min(end,start+w.end),'text':w.word.strip()} for w in (seg.words or []) if w.word.strip()]})
                update('Transcribiendo audio · CPU',15+int(38*min(1,(start+seg.end)/max(total,1))))
            detected=info.language
        if batch and not state['lang'] and detected:state['lang']=detected
        state['segments'].extend(batch);state['next']=end
        atomic_json(checkpoint,state)
        update('Transcripción guardada',15+int(38*end/max(total,1)))
    atomic_json(folder/'transcript.json',state['segments'])
    audio.unlink(missing_ok=True);result.unlink(missing_ok=True)
    return state['segments'],state['lang'] or (language if language!='auto' else 'es')

def tokens(text):
    return [w for w in re.findall(r'[^\W\d_]{3,}',text.lower()) if w not in STOP]

def make_title(text, lang):
    sentences=re.split(r'(?<=[.!?¡¿])\s+|\n',text)
    def quality(s):
        n=len(s.split()); return len(HOOK.findall(s))*3+int('?' in s or '!' in s)*2+min(n,14)/4-(max(0,n-20)/4)
    usable=[s.strip(' -–.,') for s in sentences if 4<=len(s.split())<=35]
    best=max(usable,key=quality,default=' '.join(text.split()[:13]))
    best=' '.join(best.split()[:14]).strip(' .,;:–-')
    if len(best)>90: best=best[:87].rsplit(' ',1)[0]+'…'
    if not best: return 'Un momento para recordar' if lang=='es' else 'A moment worth watching'
    return best[0].upper()+best[1:]

def select_clips(segments,total,count,maxlen,lang):
    if not segments: raise RuntimeError('No se ha detectado voz en el vídeo. Prueba con otro vídeo o idioma.')
    # Candidate windows begin on speech boundaries; no overlapping selections.
    target=min(maxlen, max(20, total/count))
    if total>=count*120: target=min(maxlen,max(120,target))
    step=max(10,target/3)
    starts=[0.0]; last=0
    for s in segments:
        if s['start']-last>=step and s['start']<total-min(15,target*.5):
            last=s['start']; starts.append(last)
    # Include tail and evenly spaced alternatives for coverage.
    starts += [max(0,total-target), *[i*target for i in range(count) if i*target<total-10]]
    all_freq=collections.Counter(w for s in segments for w in tokens(s['text']))
    candidates=[]
    for start in sorted(set(round(x,2) for x in starts)):
        end=min(total,start+target)
        if end-start<min(15,target*.6): continue
        nearby=[s for s in segments if s['end']>start and s['start']<end]
        if not nearby: continue
        endings=[s['end'] for s in nearby if start+target*.82<=s['end']<=end]
        if endings: end=max(endings)
        relevant=[s for s in nearby if s['start']<end]
        text=' '.join(s['text'] for s in relevant)
        ts=tokens(text); speech=sum(max(0,min(end,s['end'])-max(start,s['start'])) for s in relevant)
        rare=sum(1/math.sqrt(all_freq[w]) for w in set(ts))/max(1,len(set(ts)))
        hooks=len(HOOK.findall(text)); punctuation=text.count('!')+text.count('?')
        score=4*min(1,speech/max(1,end-start)) + 2*min(1,len(ts)/max(1,(end-start)*1.8)) + 1.5*rare + min(4,hooks*.35+punctuation*.15)
        candidates.append({'start':start,'end':end,'text':text,'score':score,'title':make_title(text,lang)})
    chosen=[]
    for c in sorted(candidates,key=lambda x:x['score'],reverse=True):
        if all(c['end']<=x['start']+.05 or c['start']>=x['end']-.05 for x in chosen):
            chosen.append(c)
            if len(chosen)==count: break
    # Greedy ranking can leave gaps; compare with a regular disjoint partition.
    regular=[]
    for i in range(count):
        a=i*total/count; b=min(total,a+min(maxlen,total/count))
        if b-a<min(15,total/count*.6): continue
        options=[c for c in candidates if c['start']>=a-.05 and c['end']<=min(total,(i+1)*total/count)+.05]
        if options: regular.append(max(options,key=lambda c:c['score'])); continue
        near=[s for s in segments if s['start']<b and s['end']>a]
        if not near: continue
        text=' '.join(s['text'] for s in near)
        regular.append({'start':a,'end':b,'text':text,'score':0,'title':make_title(text,lang)})
    if len(regular)>len(chosen): chosen=regular
    return sorted(chosen,key=lambda c:c['score'],reverse=True)[:count]

def ass_time(t):
    n=max(0,round(t*100)); h,n=divmod(n,360000); m,n=divmod(n,6000); s,cs=divmod(n,100)
    return f'{h}:{m:02}:{s:02}.{cs:02}'

def ass_text(t):
    return t.replace('\\','／').replace('{','(').replace('}',')').replace('\n',' ')

def captions(segments,start,end,file,w,h,style,editing="original",title="",lang="es",correct=True,censor=True,split_height=0):
    color='&H0000E8FF' if style=='yellow' else '&H00FFFFFF'
    font=max(30,round(w*.057)); margin=round(h*.18)
    if editing=="dynamic": font=round(w*.060)
    hook_margin=split_height+round(h*.022) if split_height else round(h*.10)
    header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{font},{color},&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,50,50,{margin},1
Style: Hook,Arial,{round(w*.052)},&H00FFFFFF,&H00FFFFFF,&H00000000,&HAA000000,-1,0,0,0,100,100,0,0,3,10,0,8,55,55,{hook_margin},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    lines=[]
    sentence_start=True
    title=review(title,lang,correct,censor,True)
    if editing=='dynamic' and title.strip():
        wrapped=r'\N'.join(ass_text(x) for x in textwrap.wrap(title.strip(),width=25,break_long_words=True,break_on_hyphens=False)[:5])
        lines.append(f'Dialogue: 1,0:00:00.00,{ass_time(min(3.2,(end-start)*.35))},Hook,,0,0,0,,'+r'{\fad(100,220)}'+wrapped)
    def emit(group):
        nonlocal sentence_start
        if not group:return
        a=max(start,group[0]['start'])-start; b=min(end,group[-1]['end'])-start
        if b<=a:return
        text=' '.join(x['text'] for x in group)
        display=ass_text(review(text,lang,correct,censor,sentence_start))
        sentence_start=bool(re.search(r'[.!?…][\"»)]*$',text.strip()))
        if editing=='dynamic':
            # Static emphasis within each phrase; not fabricated word-level timing.
            items=display.split(); focus=max(range(len(items)),key=lambda i:(bool(HOOK.search(items[i])),len(items[i])),default=-1)
            if focus>=0 and len(items[focus])>=4:
                items[focus]=r'{\c&H0000E8FF&}'+items[focus]+r'{\c}';display=' '.join(items)
            display=r'{\fscx94\fscy94\t(0,100,\fscx100\fscy100)}'+display
        lines.append(f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Default,,0,0,0,,{display}')
    for s in segments:
        if s['end']<=start or s['start']>=end:continue
        words=[x for x in s.get('words',[]) if x['start'] is not None and x['end'] is not None and x['end']>start and x['start']<end]
        if not words:
            emit([{'start':s['start'],'end':s['end'],'text':s['text']}]);continue
        group=[]
        for word in words:
            if group and (len(group)>=6 or len(' '.join(x['text'] for x in group))+len(word['text'])>36 or word['end']-group[0]['start']>2.9 or word['start']-group[-1]['end']>.7):
                emit(group);group=[]
            group.append(word)
        emit(group)
    file.write_text(header+'\n'.join(lines)+'\n',encoding='utf-8')

def render(source,folder,clip,segments,index,settings):
    w,h=(1080,1920) if settings['quality']=='1080' else (720,1280)
    ass=folder/f'clip_{index:02}.ass'; out=folder/f'clip_{index:02}.mp4'
    editing=settings.get('editing','dynamic'); length=clip['end']-clip['start']
    layout=settings.get('layout','fit'); split_height=0; region=None; framing_status=layout
    if layout=='split':
        split_height=round(h*.36/2)*2
        info=json.loads(run([FFPROBE,'-v','error','-select_streams','v:0','-show_entries','stream=width,height','-of','json',str(source)]))['streams'][0]
        sw,sh=info['width'],info['height']
        region,framing_status=framing.choose(source,clip['start'],clip['end'],sw,sh,w/split_height,settings)
        if region is None:
            split_height=0;layout='fit';print('Webcam no identificada con confianza; conservando video completo.',flush=True)
    settings['_framing_status']=framing_status
    captions(segments,clip['start'],clip['end'],ass,w,h,settings['style'],editing,clip['title'],clip.get('lang',settings.get('_lang','es')),settings.get('proofread',True),settings.get('censor',True),split_height)
    # Keep fades after the subtitle overlay, and avoid fading out spoken words.
    visual=''
    audio=[]
    if editing!='original':
        fade=min(.48,length*.12)
        visual=f',fade=t=out:st={length-fade:.4f}:d={fade:.4f}'
        last=max((min(clip['end'],s['end']) for s in segments if s['start']<clip['end'] and s['end']>clip['start']),default=clip['end'])
        tail=max(0,clip['end']-last)
        afade=min(.55,max(.04,tail))
        audio=['-af',f'afade=t=in:st=0:d=0.035,afade=t=out:st={length-afade:.4f}:d={afade:.4f}']
    pre=''
    if editing=='dynamic' and not region:
        # Smooth 4% punch-ins: one opening, another near a verbal hook if available.
        centers=[1.0]
        hooks=[s['start']-clip['start'] for s in segments if clip['start']+5<s['start']<clip['end']-4 and HOOK.search(s['text'])]
        if hooks: centers.append(hooks[0]+.65)
        pulses='+'.join(f'if(lt(abs(on/30-{c:.3f}),1.0),0.04*pow(cos(PI*(on/30-{c:.3f})/2),2),0)' for c in centers)
        pre=f",fps=30,zoompan=z='1+{pulses}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={w}x{h}:fps=30"
    if region:
        x,y,cw,ch=region; bottom=h-split_height
        # No camera zoom on this layout: the detected head must remain visible.
        face=f'[face]crop={cw}:{ch}:{x}:{y},scale={w}:{split_height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{split_height}:(ow-iw)/2:(oh-ih)/2:color=0x141519,setsar=1[cam]'
        if settings.get('gameplay','fit')=='crop':
            game=f'[game]scale={w}:{bottom}:force_original_aspect_ratio=increase,crop={w}:{bottom},setsar=1[play]'
            graph=f'[0:v]split=2[face][game];{face};{game};[cam][play]vstack=inputs=2,subtitles={ass.name}{visual}[v]'
        else:
            game=f'[game]scale={w}:{bottom}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[front];[bg]scale={w}:{bottom}:force_original_aspect_ratio=increase,crop={w}:{bottom},boxblur=18:2,setsar=1[back];[back][front]overlay=(W-w)/2:(H-h)/2[play]'
            graph=f'[0:v]split=3[face][game][bg];{face};{game};[cam][play]vstack=inputs=2,subtitles={ass.name}{visual}[v]'
    elif layout=='crop':
        graph=f'[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1{pre},subtitles={ass.name}{visual}[v]'
    else:
        graph=f'[0:v]split=2[bg][fg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:2[back];[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[front];[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1{pre},subtitles={ass.name}{visual}[v]'
    common=[FFMPEG,'-hide_banner','-loglevel','error','-y','-ss',str(clip['start']),'-i',str(source),'-t',str(clip['end']-clip['start']),'-filter_complex_threads','2','-filter_complex',graph,'-map','[v]','-map','0:a:0?']
    tmp=folder/f'clip_{index:02}.part.mp4'
    tail=audio+['-pix_fmt','yuv420p','-r','30','-c:a','aac','-b:a','128k','-movflags','+faststart',str(tmp)]
    cpu=['-c:v','libx264','-preset','veryfast','-crf','22','-threads','4']
    try:
        if settings.get('acceleration','auto')!='cpu' and not settings.get('_amf_failed'):
            try:
                bitrate='8M' if w==1080 else '4M'
                run(common+['-c:v','h264_amf','-quality','speed','-b:v',bitrate]+tail,cwd=folder)
            except RuntimeError as e:
                print('AMD AMF falló; usando CPU:',e,flush=True);settings['_amf_failed']=True
                run(common+cpu+tail,cwd=folder)
        else:run(common+cpu+tail,cwd=folder)
        os.replace(tmp,out)
    finally:tmp.unlink(missing_ok=True)
    return out.name

def process(folder, settings, update, publish, existing=None):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'): raise RuntimeError('Instala FFmpeg y añade ffmpeg y ffprobe al PATH.')
    if settings.get('url'):
        marker=folder/'source_ready.json'; source=None
        if marker.exists():
            name=json.loads(marker.read_text(encoding='utf-8'))['file']; candidate=folder/Path(name).name
            if candidate.is_file():
                try:
                    if duration(candidate)>0:source=candidate
                except Exception:pass
        if source is None:
            update('Descargando vídeo autorizado',5);source=download(settings['url'],folder)
            atomic_json(marker,{'file':source.name})
    else: source=folder/settings['source']
    total=duration(source)
    if total<5: raise RuntimeError('El vídeo debe durar al menos 5 segundos.')
    update('Preparando modelo de voz',12)
    segments,lang=transcribe(source,folder,update,settings['model'],settings['language'],total,settings.get('acceleration','auto'))
    settings['_lang']=lang
    update('Buscando momentos con potencial de interacción',55)
    count=min(settings['count'],max(1,int(total/15)))
    plan=folder/'clip_plan.json'
    if plan.exists():chosen=json.loads(plan.read_text(encoding='utf-8'))
    else:
        chosen=viral.select(segments,total,count,settings['maxlen'],lang)
        atomic_json(plan,chosen)
    if not chosen: raise RuntimeError('No se han encontrado fragmentos de voz adecuados.')
    update('Consultando tendencias de hoy',56)
    snapshot=viral.trends()
    atomic_json(folder/'trends_snapshot.json',snapshot)
    for i,c in enumerate(chosen,1):
        update(f'Exportando clip {i} de {len(chosen)}',58+int(40*(i-1)/len(chosen)))
        if any(x['id']==i and (folder/x['file']).is_file() for x in (existing or [])):continue
        c=dict(c);c['lang']=c.get('lang',lang)
        c['title']=review(c['title'],c['lang'],settings.get('proofread',True),settings.get('censor',True),True)
        filename=render(source,folder,c,segments,i,settings)
        publish({'id':i,'file':filename,'framing':settings.get('_framing_status'),'title':c['title'],'start':round(c['start'],2),'end':round(c['end'],2),'excerpt':c['text'][:320],'duration':round(c['end']-c['start'],2),'viral':viral.metadata(c,snapshot,settings.get('manual_trends',''))})
    update('Clips preparados',100)
