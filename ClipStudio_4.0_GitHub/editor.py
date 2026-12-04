"""Manual editing and local preference learning. No external AI service."""
import collections, json, math, os, re, tempfile
from pathlib import Path
import viral
from subtitle_review import review
ROOT=Path(__file__).resolve().parent
PROFILE=Path(os.environ.get('CLIP_PROFILE_FILE', str(ROOT/'editor_preferences.json')))

def read(path,default):
    try:return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return default

def profile(path=None):return read(Path(path) if path else PROFILE,{})

def features(text,length):
    return {'topics':list(dict.fromkeys(viral.keywords(text)))[:40],'groups':[k for k,v in viral.signals(text).items() if v], 'duration':round(length,1)}

def learn(key,text,length,vote,profile_path=None):
    from engine import atomic_json
    target=Path(profile_path) if profile_path else PROFILE
    p=profile(target)
    if vote==0:p.pop(key,None)
    else:p[key]={**features(text,length),'vote':vote}
    atomic_json(target,p)

def summary(profile_path=None):
    p=profile(profile_path);pos=[x for x in p.values() if x['vote']>0];neg=[x for x in p.values() if x['vote']<0]
    groups=collections.Counter(k for x in pos for k in x['groups']); topics=collections.Counter(k for x in pos for k in x['topics'])
    return {'positive':len(pos),'negative':len(neg),'groups':[k for k,_ in groups.most_common(3)],'topics':[k for k,_ in topics.most_common(6)],'duration':round(sum(x['duration'] for x in pos)/len(pos)) if pos else None}

def boost(text,length,p=None):
    p=profile() if p is None else p;f=features(text,length);a=set(f['topics']);g=set(f['groups']);scores=[]
    for x in p.values():
        b=set(x['topics']);h=set(x['groups']);sim=len(a&b)/max(1,len(a|b));style=len(g&h)/max(1,len(g|h));dur=max(0,1-abs(length-x['duration'])/90)
        scores.append(x['vote']*(2.5*sim+1.6*style+.6*dur))
    return max(-4,min(4,sum(scores)/max(1,len(scores)**.5)))

def source_for(folder,settings,update=None):
    from engine import download,duration,atomic_json
    if settings.get('source'):
        source=folder/Path(settings['source']).name
        if source.is_file():return source
    marker=folder/'source_ready.json';name=read(marker,{}).get('file','');p=folder/Path(name).name
    if name and p.is_file():return p
    if update and settings.get('url'):
        update('Descargando vídeo original',5);p=download(settings['url'],folder);atomic_json(marker,{'file':p.name});return p
    raise ValueError('El vídeo original todavía no está disponible.')

def bounds(d,total):
    a=float(d['start']);b=float(d['end'])
    if not math.isfinite(a) or not math.isfinite(b) or a<0 or b>total+.05 or b-a<.25 or b-a>180.001:raise ValueError('Selecciona un intervalo válido entre 0,25 y 180 segundos.')
    return round(a,3),round(min(b,total),3)

def rows_for(segments,a,b,settings,lang):
    rows=[]
    for s in segments:
        if s['end']<=a or s['start']>=b:continue
        words=[w for w in s.get('words',[]) if w.get('start') is not None and w.get('end') is not None and w['end']>a and w['start']<b]
        if words:
            groups=[];group=[]
            for w in words:
                if group and (len(group)>=6 or len(' '.join(t['text'] for t in group))+len(w['text'])>36 or w['end']-group[0]['start']>2.9):groups.append(group);group=[]
                group.append(w)
            if group:groups.append(group)
            items=[{'start':g[0]['start'],'end':g[-1]['end'],'text':' '.join(w['text'] for w in g)} for g in groups]
        else:items=[s]
        for x in items:
            t=review(x['text'],lang,settings.get('proofread',True),settings.get('censor',True),False)
            rows.append({'start':round(max(a,x['start']),3),'end':round(min(b,x['end']),3),'text':t})
    return rows

def validate_rows(rows,a,b):
    if not isinstance(rows,list) or len(rows)>1500:raise ValueError('Demasiados subtítulos.')
    out=[]
    for r in rows:
        x=float(r['start']);y=float(r['end']);t=str(r['text']).strip()
        if not math.isfinite(x) or not math.isfinite(y) or x<a-.001 or y>b+.001 or y<=x or len(t)>300:raise ValueError('Revisa los tiempos y texto de cada subtítulo (dentro del clip, máximo 300 caracteres).')
        if t:out.append({'start':max(a,x),'end':min(b,y),'text':t,'words':[]})
    return sorted(out,key=lambda r:r['start'])

def execute(folder,job,update,publish):
    from engine import duration,atomic_json,transcribe,run,FFMPEG,render
    s=dict(job['settings']);action=job.get('editor_action','prepare');source=source_for(folder,s,update);total=duration(source)
    atomic_json(folder/'editor_source.json',{'duration':total,'file':source.name})
    if action=='prepare':return
    if action=='recommend':
        update('Analizando vídeo para recomendaciones',12)
        segments,lang=transcribe(source,folder,update,s['model'],s['language'],total,s.get('acceleration','auto'))
        atomic_json(folder/'transcript.json',segments)
        items=viral.select(segments,total,8,s['maxlen'],lang)
        atomic_json(folder/'editor_recommendations.json',items);return
    d=job['editor_request'];a,b=bounds(d,total)
    if action=='transcribe':
        full=folder/'transcript.json'
        lang=s['language'] if s['language']!='auto' else 'es'
        if full.exists():segments=read(full,[]);lang=read(folder/'transcript_checkpoint.json',{}).get('lang') or lang
        else:
            # Transcribe only the chosen excerpt, with independent checkpoint.
            work=folder/'editor_audio';work.mkdir(exist_ok=True);audio=work/'selected.wav'
            sig={'start':a,'end':b,'source':source.name}
            if read(work/'selection.json',{})!=sig or not audio.exists():
                run([FFMPEG,'-hide_banner','-loglevel','error','-y','-ss',str(a),'-i',str(source),'-t',str(b-a),'-vn','-ac','1','-ar','16000',str(audio)])
                atomic_json(work/'selection.json',sig)
            segments,lang=transcribe(audio,work,update,s['model'],s['language'],duration(audio),s.get('acceleration','auto'))
            segments=[{**x,'start':x['start']+a,'end':x['end']+a,'words':[{**w,'start':None if w['start'] is None else w['start']+a,'end':None if w['end'] is None else w['end']+a} for w in x.get('words',[])]} for x in segments]
        rows=rows_for(segments,a,b,s,lang);title=review(viral.title_for(rows,'',lang),lang,s.get('proofread',True),s.get('censor',True),True)
        atomic_json(folder/'editor_draft.json',{'start':a,'end':b,'rows':rows,'title':title,'lang':lang});return
    if action=='export':
        rows=validate_rows(d['rows'],a,b);title=str(d['title']).strip()[:150];lang=d.get('lang','es');text=' '.join(x['text'] for x in rows)
        if not title:raise ValueError('Escribe un título.')
        c={'start':a,'end':b,'title':title,'text':text,'lang':lang,'kind':'Edición manual'}
        index=int(d.get('export_index') or (max([x['id'] for x in job['clips']]+[0])+1))
        if any(x['id']==index and (folder/x['file']).is_file() for x in job['clips']):return
        if index>99:raise ValueError('Máximo de 99 clips por proyecto.')
        # The editor text is authoritative; do not silently re-correct it.
        s.update(proofread=False,censor=False);update('Exportando clip manual',65)
        filename=render(source,folder,c,rows,index,s)
        atomic_json(folder/f'editor_clip_{index:02}.json',{'start':a,'end':b,'rows':rows,'title':title,'lang':lang})
        snapshot=viral.trends();publish({'id':index,'file':filename,'framing':s.get('_framing_status'),'title':title,'start':a,'end':b,'duration':round(b-a,2),'excerpt':text[:320],'manual':True,'viral':viral.metadata(c,snapshot,s.get('manual_trends',''))})
        # Learn in the server on receipt of the published event, serialized by its lock.
        return
    raise ValueError('Acción desconocida')
