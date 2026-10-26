"""按原图内容、选区、模型缓存读图；后续问题由文字模型回答。"""
from pathlib import Path
import threading
from ledger import atomic_write_json, content_hash, load_json, sha256_file

LOCK=threading.RLock()


def read(course_dir,image,box,model,page_text,loader):
    key=content_hash({'v':1,'image':sha256_file(image),'box':box,'model':model,'text':page_text})
    target=Path(course_dir)/'.ledger'/'visual_reads.json'
    with LOCK:
        data=load_json(str(target),{'version':1,'reads':{}})
        if key in data['reads']:return {**data['reads'][key],'cached':True}
        result=loader()
        if result.get('ok'):
            data['reads'][key]={k:result[k] for k in ('ok','transcript','latex','explanation') if k in result}
            atomic_write_json(str(target),data)
        return {**result,'cached':False}
