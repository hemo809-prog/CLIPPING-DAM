"""Stable per-clip webcam framing; manual placement is always available."""
import math

def box_at(cx, cy, bw, bh, sw, sh):
    bw=max(2,min(sw, int(bw)//2*2)); bh=max(2,min(sh,int(bh)//2*2))
    x=max(0,min(sw-bw,int(cx-bw/2)))//2*2
    y=max(0,min(sh-bh,int(cy-bh/2)))//2*2
    return x,y,bw,bh

def manual_box(sw,sh,position,percent=30):
    bw=sw*percent/100; bh=sh*percent/100
    if position=='custom': raise ValueError('Custom coordinates required')
    return box_at(bw/2 if position.endswith('left') else sw-bw/2,
                  bh/2 if position.startswith('top') else sh-bh/2,bw,bh,sw,sh)

def detect(source,start,end,sw,sh,aspect):
    import cv2
    cv2.setNumThreads(1)
    cap=cv2.VideoCapture(str(source)); clusters=[]
    try:
        if not cap.isOpened():return None
        detector=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
        if detector.empty():return None
        # Sample only a few frames per clip. Favor a stationary face over moving characters.
        for i in range(7):
            at=start+(end-start)*(i+.5)/7
            cap.set(cv2.CAP_PROP_POS_MSEC,at*1000)
            ok,frame=cap.read()
            if not ok:continue
            fh,fw=frame.shape[:2]; scale=min(1,960/fw)
            if scale<1:frame=cv2.resize(frame,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            gh,gw=frame.shape[:2]
            gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
            hits=detector.detectMultiScale(gray,scaleFactor=1.1,minNeighbors=5,minSize=(24,24))
            if not len(hits):hits=detector.detectMultiScale(cv2.equalizeHist(gray),scaleFactor=1.1,minNeighbors=5,minSize=(24,24))
            for x,y,w,h in hits:
                cx=(x+w/2)/gw;cy=(y+h/2)/gh; rw=w/gw;rh=h/gh
                # Webcam usually lives at an edge; central faces remain candidates.
                match=next((c for c in clusters if abs(c['cx']-cx)<.075 and abs(c['cy']-cy)<.09 and .45<c['rw']/rw<2.2),None)
                if match is None:
                    match={'cx':cx,'cy':cy,'rw':rw,'rh':rh,'hits':set(),'boxes':[]};clusters.append(match)
                if i not in match['hits']:
                    match['hits'].add(i);match['boxes'].append((cx,cy,rw,rh))
                    for k,j in [('cx',0),('cy',1),('rw',2),('rh',3)]:match[k]=sum(b[j] for b in match['boxes'])/len(match['boxes'])
        viable=[c for c in clusters if len(c['hits'])>=3]
        if not viable:return None
        def rank(c):
            edge=(c['cx']<.31 or c['cx']>.69) and (c['cy']<.38 or c['cy']>.62)
            return len(c['hits'])*2+3*edge+min(2,c['rw']*8)
        c=max(viable,key=rank)
        # Enclose all sampled face locations, with generous head/shoulder margins.
        left=min(b[0]-b[2]/2 for b in c['boxes'])*sw;right=max(b[0]+b[2]/2 for b in c['boxes'])*sw
        top=min(b[1]-b[3]/2 for b in c['boxes'])*sh;bottom=max(b[1]+b[3]/2 for b in c['boxes'])*sh
        bh=max((bottom-top)*2.65,(right-left)*2.55/aspect);bw=bh*aspect
        if bw>sw:bw=sw;bh=min(sh,bw/aspect)
        if bh>sh:bh=sh;bw=min(sw,bh*aspect)
        return box_at((left+right)/2,(top+bottom)/2+(bottom-top)*.22,bw,bh,sw,sh)
    finally:cap.release()

def choose(source,start,end,sw,sh,aspect,settings):
    position=settings.get('webcam','auto');size=int(settings.get('webcam_size',30))
    if position=='custom':
        x,y,w,h=(float(settings.get('webcam_'+k, v)) for k,v in zip('xywh',(0,0,30,30)))
        return box_at((x+w/2)*sw/100,(y+h/2)*sh/100,w*sw/100,h*sh/100,sw,sh),'manual'
    if position!='auto':return manual_box(sw,sh,position,size),'manual'
    try:
        region=detect(source,start,end,sw,sh,aspect)
        if region:return region,'auto'
    except Exception as e:print('Encuadre automatico no disponible:',e,flush=True)
    return None,'fallback'
