"""Run each project in its own killable process, including native transcription."""
import json, sys, traceback
from pathlib import Path
from engine import process
PREFIX='CLIPSTUDIO_EVENT:'
def emit(kind, **data):
    print(PREFIX+json.dumps({'kind':kind,**data},ensure_ascii=True),flush=True)
if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    try:
        job=json.loads((folder/'job.json').read_text(encoding='utf-8'))
        if job.get('editor_action'):
            from editor import execute
            execute(folder,job,lambda stage,percent:emit('update',stage=stage,progress=percent),lambda clip:emit('clip',clip=clip))
        else:
            process(folder,dict(job['settings']),lambda stage,percent:emit('update',stage=stage,progress=percent),lambda clip:emit('clip',clip=clip),job['clips'])
        emit('done')
    except Exception as e:
        emit('error',error=str(e));traceback.print_exc();sys.exit(1)
