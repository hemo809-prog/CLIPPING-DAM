"""Local editorial heuristics and date-checked public search trends."""
import collections, datetime as dt, email.utils, re, unicodedata, urllib.request, xml.etree.ElementTree as ET
from bisect import bisect_left

GROUPS = {
 'Debate y desacuerdo': (r'no estoy de acuerdo|no tienes razón|no tiene sentido|discrepo|me parece (?:mal|fatal|absurdo)|(?:yo )?creo que|en mi opinión|estás equivocado|es injusto|polémic\w*|controvers\w*|debate|hipocresía|contradicción|no comparto|i disagree|in my opinion|unfair|controversial|no hi estic d.acord|em sembla', 3.2),
 'Sorpresa y revelación': (r'no me lo creo|no te lo vas a creer|no sabía|nadie sabe|te voy a contar|la verdad es|confieso|secreto|increíble|impresionante|alucinante|qué locura|no puede ser|me sorprend|i can.t believe|the truth is|secret|surpris\w*|increïble', 2.6),
 'Humor y reacción verbal': (r'jajaja|me parto|qué risa|me muero de risa|qué locura|madre mía|hostia|no puede ser|hilarante|qué fuerte|oh my god|hilarious|laugh\w*', 2.1),
 'Pregunta y reflexión': (r'por qué|qué opin\w*|qué harías|cómo puede|qué pens\w*|imagina que|y si|what if|what do you think|why|què en pens', 1.8),
}
STOP=set('que quien quién quienes cuando cómo como cual cuál cuanto cuánto donde dónde de la el los las un una unos unas y o en es por para con se al del lo le me te si sí no yo tu tú su mi muy más mas esto eso esta este hay son ser estoy está están pero porque pues aquí ahí allí entonces a ya ha he han qué todo todos nada algo cosa cosas gente bueno vale claro vamos decir dijo dice hacer hecho tengo tiene tienen sabes verdad realmente literalmente simplemente ahora antes después momento video vídeo directo vez veces siempre nunca the a an and or of to in is it you i we they that this for on with are be was were what how why just really like know think would could should have has not but from about there their here your'.split())

def norm(s):
 return ''.join(c for c in unicodedata.normalize('NFKD',s.lower()) if not unicodedata.combining(c))
def words(s):
 return re.findall(r'[^\W_]+',norm(s),re.UNICODE)
def keywords(s):
 return [w for w in words(s) if len(w)>=4 and not w.isdigit() and w not in STOP]
def hashtag(s):
 return '#'+''.join(w.capitalize() for w in words(s))[:60] if words(s) else ''
def signals(s):
 return {k:len(re.findall(p,s,re.I)) for k,(p,_) in GROUPS.items()}
def title_for(parts,kind,lang):
 # Quote only actual transcript text; avoid fragments that imply invented claims.
 lines=[re.sub(r'\s+',' ',p['text']).strip() for p in parts]
 options=[s for s in lines if 5<=len(s.split())<=19 and len(s)<=105 and re.search(r'[.!?]$',s)]
 options=options or [s for s in lines if 5<=len(s.split())<=19 and len(s)<=105]
 def rank(s):return sum(min(2,v)*GROUPS[k][1] for k,v in signals(s).items())+min(len(s.split()),12)*.15
 if options:
  s=max(options,key=rank); return s[0].upper()+s[1:]
 return {'en':'What do you think of this moment?','ca':'Què en penses, d’aquest moment?'}.get(lang,'¿Qué opinas de este momento?')

def select(segments,total,count,maxlen,lang):
 from editor import boost,profile
 prefs=profile()
 segs=sorted([s for s in segments if s.get('text','').strip()],key=lambda s:s['start'])
 if not segs: raise RuntimeError('No se ha detectado voz en el vídeo.')
 starts=[s['start'] for s in segs]; freq=collections.Counter(w for s in segs for w in keywords(s['text']))
 lengths=sorted(set(min(maxlen,v) for v in (60,90,120,150,180,maxlen)))
 candidates=[]; prev=-999
 for i,s in enumerate(segs):
  a=max(0,s['start']-.15)
  if a-prev<8:continue
  prev=a
  for length in lengths:
   j=bisect_left(starts,a+length,i+1)
   while j>i and segs[j-1]['end']>a+length:j-=1
   if j<=i:continue
   # Choose a sentence/gap near the intended ending, leaving breathing room.
   # Never extend into the next utterance or past the duration limit.
   latest=j
   def boundary(k):
    last=segs[k-1]; next_start=segs[k]['start'] if k<len(segs) else total
    tail=max(0,min(.85,next_start-last['end'],total-last['end'],a+length-last['end']))
    punct=bool(re.search(r'[.!?…][\"”’)]*$',last['text'].strip()))
    return (3*punct+2*min(1,tail/.7)-.055*(segs[latest-1]['end']-last['end']),tail)
   eligible=[k for k in range(i+1,latest+1) if segs[k-1]['end']>=a+min(length*.65,max(18,length-18))]
   if eligible:j=max(eligible,key=lambda k:boundary(k)[0])
   _,tail=boundary(j)
   b=min(total,segs[j-1]['end']+tail,a+length)
   if b-a<min(18,length*.65):continue
   parts=segs[i:j]; txt=' '.join(x['text'] for x in parts)
   sig=signals(txt); first=signals(' '.join(x['text'] for x in parts if x['start']<a+12))
   density=min(1,sum(max(0,x['end']-x['start']) for x in parts)/max(1,b-a))
   if density<.28:continue
   local=collections.Counter(keywords(txt)); total_words=len(txt.split()); unique=len(local)
   if total_words<15:continue
   engagement=sum(min(4,v)*GROUPS[k][1] for k,v in sig.items())
   hook=sum(min(2,v)*GROUPS[k][1] for k,v in first.items())
   repetition=max(0,max(local.values(),default=0)/max(1,total_words)-.08)*15
   # Penalize empty/slow openings, repeated filler, incomplete sentence endings.
   intro=parts[0]['text'].strip(); outro=parts[-1]['text'].strip()
   continuity=(2 if re.search(r'[.!?…]$',outro) else 0)+min(1,tail/.7)-(1.2 if re.match(r'^(?:y|pero|entonces|porque|and|but)\b',intro,re.I) else 0)
   score=4*density+min(12,engagement*60/max(45,b-a))+min(7,hook)+min(3,unique/18)+continuity-repetition
   score+=boost(txt,b-a,prefs)
   kind=max(sig,key=lambda k:sig[k]*GROUPS[k][1]) if any(sig.values()) else 'Conversación destacada'
   candidates.append({'start':a,'end':b,'text':txt,'score':round(score,2),'kind':kind,'title':title_for(parts,kind,lang),'signals':sig,'lang':lang})
 chosen=[]
 for c in sorted(candidates,key=lambda x:x['score'],reverse=True):
  if all(c['end']<=x['start'] or c['start']>=x['end'] for x in chosen):
   chosen.append(c)
   if len(chosen)>=count:break
 # Never force low-quality filler or overlap to reach a target number.
 return chosen

def parse_feed(data,now):
 root=ET.fromstring(data); out=[]
 for item in root.findall('.//item'):
  title=(item.findtext('title') or '').strip(); date=item.findtext('pubDate')
  if not title or not date:continue
  try:
   stamp=email.utils.parsedate_to_datetime(date).astimezone(now.tzinfo)
   if stamp.date()!=now.date() or stamp>now+dt.timedelta(minutes=10):continue
  except Exception:continue
  if title not in out:out.append(title)
 return out

def trends():
 now=dt.datetime.now().astimezone(); result={'date':now.date().isoformat(),'source':'Google Trends · España (búsquedas, no hashtags de redes)','status':'unavailable','topics':[]}
 try:
  req=urllib.request.Request('https://trends.google.com/trending/rss?geo=ES',headers={'User-Agent':'ClipStudio/2.0 RSS reader'})
  with urllib.request.urlopen(req,timeout=12) as res: data=res.read(2_000_000)
  result['topics']=parse_feed(data,now);result['status']='ok' if result['topics'] else 'empty'
 except Exception:pass
 return result

def relevant(text,topic):
 tw=keywords(topic); hay=set(words(text))
 return bool(tw) and all(w in hay for w in tw) and (len(tw)>1 or len(tw[0])>=5)

def metadata(clip,snapshot,manual=''):
 txt=clip['text']; lang=clip.get('lang','es'); kind=clip.get('kind','Conversación destacada')
 local=collections.Counter(keywords(txt)); generic={'debate','opinion','increible','problema','importante','locura','mundo','personas','cosas','mucho','mejor','peor'}
 topic=[hashtag(w) for w,n in local.most_common() if w not in generic and n>=2][:4]
 if not topic:topic=[hashtag(w) for w in local if w not in generic][:2]
 trend=[hashtag(t) for t in snapshot['topics'] if relevant(txt,t)][:2]
 # Optional pasted hashtags from the platform; only match those with lexical support.
 manual_tags=[]
 for t in re.findall(r'#[\w]+',manual):
  raw=t[1:]; spaced=re.sub(r'(?<=[a-záéíóú])(?=[A-ZÁÉÍÓÚ])',' ',raw).replace('_',' ')
  if relevant(txt,spaced) or (len(raw)>=5 and norm(raw) in {''.join(words(k)) for k in local}):manual_tags.append(t)
 manual_tags=list(dict.fromkeys(manual_tags))[:3]
 question={'en':'What do you think?','ca':'Què en penses?'}.get(lang,'¿Qué opinas?')
 if kind=='Debate y desacuerdo':question={'en':'Do you agree? Why?','ca':'Hi estàs d’acord? Per què?'}.get(lang,'¿Estás de acuerdo? ¿Por qué?')
 def tags(*items):return list(dict.fromkeys(x for x in items if x))
 base=tags(*trend,*manual_tags,*topic)
 caption=clip['title']+'\n'+question
 return {'kind':kind,'score':clip.get('score'), 'question':question,'topic_tags':topic,'trend_tags':trend,'manual_tags':manual_tags,'trend_date':snapshot['date'],'trend_status':snapshot['status'],'trend_source':snapshot['source'],'platforms':{'TikTok':{'caption':caption,'tags':tags(*base)[:5]},'Instagram Reels':{'caption':caption,'tags':tags(*base)[:5]},'YouTube Shorts':{'caption':caption,'tags':tags('#Shorts',*base)[:5]}}}
