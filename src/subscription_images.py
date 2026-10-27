"""订阅生图交接与本地导入；不调用OpenAI API，也不读取API Key。"""
import base64
import hashlib
import io
import re

import webimg

MAX_BYTES=16*1024*1024


def prepare(question,answer,course,page):
    prompt=('请在Plus的普通 Chat 中使用原生生图，生成一张教学示意图。'
        '只生成一张，不要切换到Work或Codex，禁止切换到API或使用API Key；额度不足就停止。\n'
        f'对应课程：{course}，第{page}页。\n本轮问题：{question[:500]}\n'
        f'已有讲解（AI辅助材料，需核对）：\n{answer[:3000]}\n'
        '请只画能帮助解释本轮疑问的结构或机制。物理图保持给定坐标、方向、变量和边界条件一致，'
        '不要添加没有依据的数值。最多四个大号中文标签，留白充足，图中文字容易阅读；'
        '标明“AI教学示意·待核对”。生成后由我核对并导回学习库。')
    return {'ok':True,'subscription':True,'prompt':prompt,'images':[],
        'msg':'已准备本轮画图内容，尚未生成图片。复制到Plus的普通 Chat 中，用原生生图发送；生成后可导回此题。',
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


def import_image(course_dir,question,answer,data_url):
    if not isinstance(data_url,str) or len(data_url)>MAX_BYTES*4//3+200:raise ValueError('图片过大，请选择16MB以内的图片')
    if not re.match(r'^data:image/(png|jpeg|webp);base64,',data_url):raise ValueError('请选择PNG、JPEG或WebP图片')
    raw=base64.b64decode(data_url.split(',',1)[1],validate=True)
    if not raw or len(raw)>MAX_BYTES:raise ValueError('图片为空或过大')
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('PNG','JPEG','WEBP') or im.width*im.height>20_000_000:raise ValueError('图片格式或像素范围不支持')
        ext={'PNG':'.png','JPEG':'.jpg','WEBP':'.webp'}[im.format];im.verify()
    sha=hashlib.sha1(raw).hexdigest();key=hashlib.sha256((question+'\n'+answer+'\n'+sha).encode('utf-8')).hexdigest()
    data=webimg.load_ledger(course_dir)
    existing=data.get('subscription_images',{}).get(key)
    if existing:return {'ok':True,'cached':True,'subscription':True,'images':[_restore(course_dir,existing)]}
    quotes=[x.strip()[:150] for x in re.split(r'[。\n]+',answer) if len(x.strip())>=8][:3]
    image={'sha1':sha,'ext':ext,'kind':'generated','gate':None,'caption':question[:100],
        'author':'GPT订阅会话 · 用户导入','guide':'用户从订阅会话导入；请对照本轮讲解核对方向、变量和文字。',
        'origin':'subscription_user_import_unverified','question':question,
        'answer_key':hashlib.sha1(answer.encode('utf-8')).hexdigest(),
        'notes':[{'label':'对照讲解 '+str(i+1),'explanation':q,'quote':q} for i,q in enumerate(quotes)],'at':webimg._now()}
    entry={'image':image,'raw_base64':base64.b64encode(raw).decode('ascii')};_restore(course_dir,entry)
    data.setdefault('subscription_images',{})[key]=entry
    data.setdefault('by_sha1',{})[sha]={'kind':'generated','ext':ext,'origin':image['origin']}
    webimg.save_ledger(course_dir,data)
    return {'ok':True,'cached':False,'subscription':True,'images':[image]}
