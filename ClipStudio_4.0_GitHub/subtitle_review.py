"""Conservative offline Spanish orthography and optional written profanity masking."""
import re, unicodedata
# Only high-confidence forms; avoid ambiguous homophones and names.
FIX={
 'aver':'a ver','haber si':'a ver si','haver':'haber','haiga':'haya','haci':'así',
 'haci que':'así que','asique':'así que','osea':'o sea','osease':'o sea',
 'enserio':'en serio','sobretodo':'sobre todo', # removed below: also a noun
 'derrepente':'de repente','derepente':'de repente','alomejor':'a lo mejor','alomejor':'a lo mejor',
 'porfavor':'por favor','detras':'detrás','ademas':'además','tambien':'también','tampoco':'tampoco',
 'todavia':'todavía','despues':'después','entonces':'entonces','quizas':'quizás','ojala':'ojalá',
 'increible':'increíble','increibles':'increíbles','dificil':'difícil','dificiles':'difíciles','facil':'fácil','faciles':'fáciles',
 'imajinate':'imagínate','imaginate':'imagínate','escuchame':'escúchame','mirame':'mírame','dime':'dime',
 'obviamente':'obviamente','basicamente':'básicamente','literalmente':'literalmente','ultimamente':'últimamente',
 'practicamente':'prácticamente','logicamente':'lógicamente','tecnicamente':'técnicamente','automaticamente':'automáticamente',
 'rapidamente':'rápidamente','unicamente':'únicamente','supuestamente':'supuestamente','exactamente':'exactamente',
 'atencion':'atención','opinion':'opinión','opiniones':'opiniones','informacion':'información','situacion':'situación',
 'discusion':'discusión','decision':'decisión','decisiones':'decisiones','explicacion':'explicación','conversacion':'conversación',
 'reaccion':'reacción','razon':'razón','camion':'camión','camiones':'camiones','corazon':'corazón','publicacion':'publicación',
 'version':'versión','versiones':'versiones','millon':'millón','millones':'millones','miercoles':'miércoles',
 'sabado':'sábado','movil':'móvil','moviles':'móviles','videojuevos':'videojuegos','musica':'música',
 'tecnologia':'tecnología','politica':'política','politicas':'políticas','economia':'economía','fantastico':'fantástico',
 'estupido':'estúpido','estupida':'estúpida','gilipoyas':'gilipollas','gilipolas':'gilipollas','jilipollas':'gilipollas',
 'ostia':'hostia','ostias':'hostias','youtube':'YouTube','tiktok':'TikTok','instagram':'Instagram','twitch':'Twitch','gta':'GTA',
 'nose si':'no sé si','no se si':'no sé si','no se que':'no sé qué','no se como':'no sé cómo','no se donde':'no sé dónde',
 'dime que es':'dime qué es','haber que pasa':'a ver qué pasa','a ver que pasa':'a ver qué pasa',
 'que coño':'qué coño','que cojones':'qué cojones','que hostia':'qué hostia','que mierda':'qué mierda',
 'asi':'así','aqui':'aquí','alli':'allí','ahi':'ahí','jamas':'jamás','recien':'recién','segun':'según','quiza':'quizá',
 'proximamente':'próximamente','especializacion':'especialización','realizacion':'realización','organizacion':'organización',
 'comunicacion':'comunicación','conclusion':'conclusión','conclusiones':'conclusiones','comparacion':'comparación',
 'contradiccion':'contradicción','participacion':'participación','intencion':'intención','emocion':'emoción',
 'grabacion':'grabación','edicion':'edición','transmision':'transmisión','resolucion':'resolución','conexion':'conexión',
 'desconexion':'desconexión','configuracion':'configuración','instalacion':'instalación','actualizacion':'actualización',
 'subtitulo':'subtítulo','subtitulos':'subtítulos','rapido':'rápido','rapida':'rápida','rapidos':'rápidos','rapidas':'rápidas',
 'historico':'histórico','historica':'histórica','publicamente':'públicamente','ironicamente':'irónicamente',
 'comunmente':'comúnmente','especificamente':'específicamente','cientificamente':'científicamente',
 'concretamente':'concretamente','dificilmente':'difícilmente','facilmente':'fácilmente','simultaneamente':'simultáneamente',
 'vehiculo':'vehículo','vehiculos':'vehículos','helicoptero':'helicóptero','helicopteros':'helicópteros',
 'espectaculo':'espectáculo','espectaculos':'espectáculos','espectaculares':'espectaculares','mecanica':'mecánica',
 'mecanico':'mecánico','mecanicos':'mecánicos','numericamente':'numéricamente','matematicas':'matemáticas',
 'hablastes':'hablaste','dijistes':'dijiste','hicistes':'hiciste','fuistes':'fuiste','vistes':'viste',
 'exepcion':'excepción','excepcion':'excepción','excusa':'excusa','exageracion':'exageración',
 'atravez':'a través','atraves de':'a través de','deverdad':'de verdad','porcierto':'por cierto',
}
for k in ('sobretodo','politica','politicas','musica','dime que es','no se que','no se como','no se donde','que mierda','que hostia','haiga','haci','haci que','osease','haver','ostia','ostias','vistes','mecanica','mecanico','mecanicos','matematicas','rapido','rapida','rapidos','rapidas'):
    FIX.pop(k,None) # preserve valid words, colloquialisms and syntactic ambiguities
FIX={k:v for k,v in FIX.items() if k!=v}
FIX_RE=re.compile(r'(?<!\w)(?:'+'|'.join(re.escape(k) for k in sorted(FIX,key=len,reverse=True))+r')(?!\w)',re.I)
PROF=re.compile(r'(?:gilipoll(?:as?|eces|ez|ón|ona|ones|onas)|jilipollas|gilipoyas|hij[oa]s?deput[ao]s?|put[ao]s?|putad[ao]s?|putísim[oa]s?|putisim[oa]s?|putit[oa]s?|mierdas?|jod(?:er|id[oa]s?|ete|an|en|as?|es?|ió|io|iendo|ed)|coñ[oa]s?|coj(?:ón|on|ones|onud[oa]s?)|cabron(?:es|a|as)?|cabrón|hostias?|ostias?|imb[eé]cil(?:es)?|est[uú]pid[oa]s?|pendej[oa]s?|idiotas?|capull[oa]s?|subnormales?|subnormal|maric[oó]n(?:es|a|as)?|maricas?|cag(?:ar|ada|adas|ado|ados|aste|ando|o|as|an|uen)|ching(?:ar|ad[oa]s?|a|as|uen)|culer[oa]s?|carajos?|malparid[oa]s?|maldit[oa]s?|mam[oó]n(?:es|a|as)?|imbecil|imbéciles)',re.I)
EN_PROF=re.compile(r'(?:fuck(?:s|er|ers|ing|ed)?|shit(?:s|ty)?|bitch(?:es)?|asshole(?:s)?|motherfuck(?:er|ers|ing)?|dick(?:s)?|bastard(?:s)?)',re.I)
WORD=re.compile(r'[^\W\d_]+',re.UNICODE)

def preserve_case(old,new):
    if old.isupper():return new.upper()
    if old[0].isupper():return new[0].upper()+new[1:]
    return new

def masked(word):
    # Keep beginning and end readable; never alter audio.
    if len(word)<3:return word
    n=2 if len(word)>=7 else 1
    at=(len(word)-n)//2
    return word[:at]+'*'*n+word[at+n:]

def review(text,lang='es',correct=True,censor=True,capitalize=False):
    text=unicodedata.normalize('NFC',text)
    text=' '.join(text.split())
    if correct and lang=='es':
        text=FIX_RE.sub(lambda m:preserve_case(m.group(),FIX[m.group().lower()]),text)
        text=re.sub(r'\s+([,.;:!?…])',r'\1',text)
        text=re.sub(r'([¿¡])\s+',r'\1',text)
        text=re.sub(r'([.!?…])\s+([a-záéíóúüñ])',lambda m:m[1]+' '+m[2].upper(),text)
        if text.endswith('?') and '?' not in text[:-1] and '¿' not in text and ',' not in text and len(text.split())<=14:text='¿'+text
        if text.endswith('!') and '!' not in text[:-1] and '¡' not in text and ',' not in text and len(text.split())<=14:text='¡'+text
        if capitalize:text=re.sub(r'^([¿¡"“«(]*)([a-záéíóúüñ])',lambda m:m[1]+m[2].upper(),text)
    if censor:
        if lang=='es':
            text=re.sub(r'\bhij[oa]s?\s+de\s+put[ao]s?\b',lambda m:' '.join(masked(w) if w.lower()!='de' else w for w in m.group().split()),text,flags=re.I)
        rx=EN_PROF if lang=='en' else PROF if lang=='es' else None
        if rx:text=WORD.sub(lambda m:masked(m.group()) if rx.fullmatch(m.group()) else m.group(),text)
    return text
