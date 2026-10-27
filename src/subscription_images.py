"""订阅生图交接与本地导入；不调用OpenAI API，也不读取API Key。"""
import base64
import hashlib
import io
import re
import json
import threading
from urllib.parse import urlparse

import webimg

MAX_BYTES=16*1024*1024
LOCK=threading.RLock()
ACTIONS={
    'generate':('生图','使用当前普通Chat原生生图，生成一张帮助理解本轮问题的教学示意图。'),
    'search':('找图','如果当前Chat可联网，请实际检索一张与本题条件相符的参考图。给出来源页、图片链接、作者和许可；未说明就写未说明，没找到就写未找到。不要用生成图冒充查到的原图，不编造链接。'),
    'diagram':('绘制图表','用当前普通Chat原生生图绘制并美化一张清晰教学图表或受力图，不输出由本地程序继续绘制的SVG规划。'),
    'formula':('重排公式','对照附上的原件，在当前普通Chat中重新排版公式，使用原生生图给出清晰公式图稿。保留等号、分式、上下标、向量箭头、正负号、变量和条件；看不清处注明不能核实。不要输出需要学习库再次排版的TeX代码。'),
    'page':('重做课件页','对照附上的完整原页，在当前普通Chat中用原生生图重做一张易读课件页，包含原来的题目条件、数值、公式及必要图示。布局可改善，内容不得补编；不清楚处注明不能核实。请提供PNG图稿，不返回需要学习库继续绘制的页面代码。')
}


def prepare(question,answer,course,page,action='generate'):
    if action not in ACTIONS:raise ValueError('不支持这类Chat图像任务')
    label,instruction=ACTIONS[action]
    prompt=('请在Plus的普通 Chat 中处理本轮'+label+'任务。'+instruction+
        '本轮只处理一张产物，不要切换到Work或Codex，禁止切换到API或使用API Key；额度不足就停止。\n'
        f'对应课程：{course}，第{page}页。\n本轮问题：{question[:500]}\n'
        f'已有讲解（AI辅助材料，需核对）：\n{answer[:3000]}\n'
        '请只画能帮助解释本轮疑问的结构或机制。物理图保持给定坐标、方向、变量和边界条件一致，'
        '不要添加没有依据的数值。普通示意图最多四个大号中文标签；公式和课件页应保留所需内容，不适用标签数量限制。'
        'AI重做图稿标明“AI重做·待核对”；外部参考图保留来源，不将其标为AI生成。完成后由我核对并导回学习库。')
    return {'ok':True,'subscription':True,'handoff':True,'channel':'chatgpt-chat','action':action,'prompt':prompt,'images':[],
        'msg':'已准备本轮'+label+'内容，尚未生成或查到图片。复制到Plus的普通 Chat 中亲自发送；完成后导回此题。',
        'quota_note':'本地准备和导入不调用模型；消息及生图限制以普通 Chat 界面显示为准。'}


def _restore(course_dir,entry):
    raw=base64.b64decode(entry['raw_base64'],validate=True);sha=hashlib.sha1(raw).hexdigest()
    if sha!=entry['image']['sha1']:raise ValueError('订阅图片缓存校验失败')
    webimg.store_image(course_dir,{'raw':raw,'sha1':sha,'ext':entry['image']['ext']})
    return entry['image']


def rebuild(course_dir,sha):
    for entry in webimg.load_ledger(course_dir).get('subscription_images',{}).values():
        if entry['image']['sha1']==sha:_restore(course_dir,entry);return True
    return False


def _metadata(value):
    if value is None:return {}
    if not isinstance(value,dict):raise ValueError('图片来源格式不正确')
    out={}
    for key,limit in [('source_page',1200),('image_url',1200),('author',200),('license',200),('caption',300)]:
        text=value.get(key,'')
        if not isinstance(text,str) or len(text)>limit:raise ValueError('图片来源字段过长或格式不正确')
        if text.strip():out[key]=text.strip()
    for key in ('source_page','image_url'):
        if key in out:
            url=urlparse(out[key])
            if url.scheme not in ('http','https') or not url.hostname or url.username or url.password:
                raise ValueError('图片来源请填写不含账号密码的http(s)链接')
    return out


def import_image(course_dir,question,answer,data_url,*,action='generate',metadata=None):
    with LOCK:return _import_image(course_dir,question,answer,data_url,action=action,metadata=metadata)


def _import_image(course_dir,question,answer,data_url,*,action,metadata):
    if action not in ACTIONS:raise ValueError('不支持这类Chat图像任务')
    metadata=_metadata(metadata)
    if not isinstance(data_url,str) or len(data_url)>MAX_BYTES*4//3+200:raise ValueError('图片过大，请选择16MB以内的图片')
    if not re.match(r'^data:image/(png|jpeg|webp);base64,',data_url):raise ValueError('请选择PNG、JPEG或WebP图片')
    raw=base64.b64decode(data_url.split(',',1)[1],validate=True)
    if not raw or len(raw)>MAX_BYTES:raise ValueError('图片为空或过大')
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('PNG','JPEG','WEBP') or im.width*im.height>20_000_000:raise ValueError('图片格式或像素范围不支持')
        ext={'PNG':'.png','JPEG':'.jpg','WEBP':'.webp'}[im.format];width,height=im.size;im.verify()
    sha=hashlib.sha1(raw).hexdigest()
    extra='' if action=='generate' and not metadata else '\n'+json.dumps([action,metadata],ensure_ascii=False,sort_keys=True)
    key=hashlib.sha256((question+'\n'+answer+'\n'+sha+extra).encode('utf-8')).hexdigest()
    data=webimg.load_ledger(course_dir)
    existing=data.get('subscription_images',{}).get(key)
    if existing:return {'ok':True,'cached':True,'subscription':True,'images':[{**_restore(course_dir,existing),'operation':action}]}
    quotes=[x.strip()[:150] for x in re.split(r'[。\n]+',answer) if len(x.strip())>=8][:3]
    searched=action=='search'
    image={'sha1':sha,'ext':ext,'kind':'reference' if searched else 'generated','gate':None,'caption':metadata.get('caption') or question[:100],
        'author':'GPT订阅会话 · 用户导入','guide':'用户从订阅会话导入；请对照本轮讲解核对方向、变量和文字。',
        'origin':'chat_search_user_import_unverified' if searched else 'subscription_user_import_unverified','question':question,
        'operation':action,'width':width,'height':height,
        'answer_key':hashlib.sha1(answer.encode('utf-8')).hexdigest(),
        'notes':[{'label':'对照讲解 '+str(i+1),'explanation':q,'quote':q} for i,q in enumerate(quotes)],'at':webimg._now()}
    if searched:
        image.update(author=metadata.get('author') or '未说明',license=metadata.get('license') or '未说明',
                     source_page=metadata.get('source_page') or '',url=metadata.get('image_url') or '',
                     domain=urlparse(metadata.get('source_page') or metadata.get('image_url') or '').hostname or '',
                     guide='外部参考图由用户从普通Chat交接导入；来源、作者、许可和内容匹配尚未核实。')
    entry={'image':image,'raw_base64':base64.b64encode(raw).decode('ascii')};_restore(course_dir,entry)
    data.setdefault('subscription_images',{})[key]=entry
    data.setdefault('by_sha1',{})[sha]={'kind':image['kind'],'ext':ext,'origin':image['origin']}
    webimg.save_ledger(course_dir,data)
    return {'ok':True,'cached':False,'subscription':True,'images':[image]}
