"""共享引擎费用账本与请求前预算预留。金额使用百万分之一元整数。"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from functools import wraps
import io
import json
import math
import os
from pathlib import Path
import threading
from urllib.parse import urlsplit
import uuid

from ledger import atomic_write_json, load_json

LIMIT = 20_000_000
PRICE_DATE = '2026-11-06'
LOCK = threading.RLock()
CURRENT = ContextVar('learning_library_billing', default=None)


class BudgetError(RuntimeError): pass


def month():
    return datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m')


def path(lib):
    root=Path(lib).resolve();target=(root/'_费用'/'.ledger'/'billing.json').resolve()
    if root not in target.parents:raise BudgetError('费用账本路径不在学习库内')
    return target


def _read(lib):
    try:
        row=load_json(str(path(lib)),{'version':1,'calls':[]})
        if row.get('version')!=1 or not isinstance(row.get('calls'),list):raise ValueError('invalid ledger')
        return row
    except (ValueError,TypeError,OSError) as e:
        raise BudgetError('费用账本暂不可读，已停止新增收费调用，请检查费用账本') from e


@contextmanager
def _write_lock(lib):
    with LOCK:
        target=path(lib);target.parent.mkdir(parents=True,exist_ok=True)
        with open(target.with_suffix('.lock'),'a+b') as handle:
            handle.seek(0,2)
            if not handle.tell():handle.write(b'0');handle.flush()
            handle.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_LOCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX)
            try:yield
            finally:
                handle.seek(0)
                if os.name=='nt':msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
                else:fcntl.flock(handle,fcntl.LOCK_UN)


def _used(data,period):
    return int(data.get('opening',{}).get(period,0))+sum(int(c['amount_micro']) for c in data['calls'] if c['month']==period)


def status(lib):
    data=_read(lib);period=month();used=_used(data,period)
    return {'month':period,'limit_yuan':LIMIT/1e6,'used_yuan':used/1e6,
        'remaining_yuan':max(0,LIMIT-used)/1e6,'started':bool(data['calls']),
        'uncertain_calls':sum(c['status']!='usage' for c in data['calls'] if c['month']==period),
        'blocked':data.get('blocked',''),
        'opening_yuan':data.get('opening',{}).get(period,0)/1e6,'opening_confirmed':period in data.get('opening',{}),
        'price_date':PRICE_DATE,'notice':'DeepSeek API 按已核实的高峰单价保守估算，含请求前预算预留，实际扣款以供应商账单为准；GPT 订阅用量请在 ChatGPT/Codex 查看。'}


def set_opening(lib,payload):
    try:
        value=Decimal(str(payload.get('amount')))
        if not value.is_finite() or not 0<=value<=20 or payload.get('confirmed') is not True:raise ValueError('invalid opening')
        amount=int((value*1_000_000).to_integral_value(rounding=ROUND_CEILING))
    except Exception as e:raise ValueError('请填入已核对的本月既有费用，范围0至20元') from e
    with _write_lock(lib):
        data=_read(lib)
        if data.get('opening',{}).get(month())!=amount:
            data.setdefault('opening',{})[month()]=amount
            atomic_write_json(str(path(lib)),data)
    return {'ok':True,'budget':status(lib)}


def rates(base,model):
    host=urlsplit(base).hostname or '';name=str(model).lower()
    if host=='api.deepseek.com':
        if name in ('deepseek-flash','deepseek-v4-flash','deepseek-v4-flash-vision-exp','deepseek-v4.1-flash-1017','deepseek-v4-1-flash-1017'):
            return (Decimal('2'),Decimal('.04'),Decimal('8'))
        if name in ('deepseek-v4-pro','deepseek-v4-pro-0813'):return (Decimal('9'),Decimal('.30'),Decimal('27'))
    if host=='ark.cn-beijing.volces.com' and name in ('doubao-seed-2-1-pro-260915','doubao-seed-2.1-pro'):
        return (Decimal('6'),Decimal('1.2'),Decimal('30'))
    raise BudgetError('当前供应商或模型价格尚未核实，已暂停收费调用；请先补充单价，避免超出20元预算')


def _money(tokens_in,cached,tokens_out,price):
    return int(((tokens_in-cached)*price[0]+cached*price[1]+tokens_out*price[2]).to_integral_value(rounding=ROUND_CEILING))


def input_bound(payload):
    """UTF-8字节上界加消息余量；Seed图像按官方像素/1764公式加倍预留。"""
    visual=0
    def clean(value):
        nonlocal visual
        if isinstance(value,dict) and value.get('type')=='image_url':
            url=(value.get('image_url') or {}).get('url','')
            if not url.startswith('data:image/'):
                raise BudgetError('预算模式只接受本地图片，不能核算远程图片的输入量')
            try:
                from PIL import Image
                with Image.open(io.BytesIO(base64.b64decode(url.split(',',1)[1]))) as im:
                    visual+=math.ceil(im.width*im.height/1764)*2+2048
            except Exception as e:raise BudgetError('图片用量无法预估，已停止收费读取') from e
            return {'type':'image_url','image_url':'local image'}
        if isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
        if isinstance(value,list):return [clean(v) for v in value]
        return value
    text=clean(payload)
    if text.get('tools'):raise BudgetError('预算模式暂未启用付费工具，已停止本次请求')
    return len(json.dumps(text,ensure_ascii=False).encode('utf-8'))+1024+visual


def reserve(lib,qid,kind,model,amount,metadata):
    with _write_lock(lib):
        data=_read(lib);period=month()
        if data.get('blocked'):raise BudgetError(data['blocked'])
        if amount<=0 or _used(data,period)+amount>LIMIT:
            raise BudgetError('本次调用的保守预留将超过本月20元预算，已停止收费请求；已有内容仍可阅读')
        identifier=uuid.uuid4().hex
        data['calls'].append({'id':identifier,'qid':qid,'kind':kind,'model':model,'month':period,
            'amount_micro':amount,'reserved_micro':amount,'status':'reserved','meta':metadata})
        atomic_write_json(str(path(lib)),data)
        return identifier


def settle(lib,identifier,response,base):
    with _write_lock(lib):
        data=_read(lib);row=next(c for c in data['calls'] if c['id']==identifier)
        usage=(response or {}).get('usage') or {}
        try:
            ik='prompt_tokens' if 'prompt_tokens' in usage else 'input_tokens'
            ok='completion_tokens' if 'completion_tokens' in usage else 'output_tokens'
            if ik not in usage or ok not in usage:raise ValueError('missing usage')
            inp,out=int(usage[ik]),int(usage[ok])
            cached=int(usage.get('prompt_cache_hit_tokens') or (usage.get('prompt_tokens_details') or {}).get('cached_tokens') or 0)
            if min(inp,out,cached)<0 or cached>inp:raise ValueError('invalid usage')
            actual=str(response.get('model') or row['model']);price=rates(base,actual)
            row.update(model=actual,amount_micro=_money(inp,cached,out,price),status='usage',
                usage={'input':inp,'cached_input':cached,'output':out})
            if row['amount_micro']>row['reserved_micro']:
                data['blocked']='实际用量超过保守预留，已停止后续收费调用，请核对单价与供应商账单'
        except BudgetError:
            row['status']='unverified';data['blocked']='供应商返回了未核实价格的模型，已停止后续收费调用，请先核对单价'
        except (ValueError,TypeError,KeyError):row['status']='unverified'
        atomic_write_json(str(path(lib)),data)


def receipts(lib):
    result={}
    for c in _read(lib)['calls']:
        r=result.setdefault(c['qid'],{'id':c['qid'],'amount_yuan':0,'calls':0,'uncertain_calls':0,'components':[]})
        r['amount_yuan']=round(r['amount_yuan']+c['amount_micro']/1e6,6);r['calls']+=1;r['uncertain_calls']+=c['status']!='usage'
        component=next((x for x in r['components'] if x['kind']==c['kind']),None)
        if component is None:component={'kind':c['kind'],'amount_yuan':0};r['components'].append(component)
        component['amount_yuan']=round(component['amount_yuan']+c['amount_micro']/1e6,6)
    return result


class Operation:
    def __init__(self,lib,label,payload):
        self.lib=lib;self.label=label;self.id=uuid.uuid4().hex
        self.metadata={k:payload.get(k) for k in ('lesson','tid','page') if payload.get(k) is not None}
        parent=payload.get('billing_parent')
        if parent and any(c['qid']==parent and c['meta'].get('lesson')==payload.get('lesson') and c['meta'].get('tid')==payload.get('tid') for c in _read(lib)['calls']):self.id=parent
        self.before=receipts(lib).get(self.id,{}).get('amount_yuan',0)
    def reuse(self,identifier):
        if identifier:
            self.id=identifier
            self.before=receipts(self.lib).get(identifier,{}).get('amount_yuan',0)
    def receipt(self):
        r=receipts(self.lib).get(self.id,{'id':self.id,'amount_yuan':0,'calls':0,'uncertain_calls':0,'components':[]})
        return {**r,'new_amount_yuan':round(r['amount_yuan']-self.before,6),'budget':status(self.lib),'estimate':True}


@contextmanager
def operation(lib,label,payload):
    op=Operation(lib,label,payload);token=CURRENT.set(op)
    try:yield op
    finally:CURRENT.reset(token)


def current_id():
    op=CURRENT.get();return op.id if op else ''


def tracked(label):
    def decorate(fn):
        @wraps(fn)
        def run(lib,payload,*args,**kwargs):
            with operation(lib,label,payload) as op:
                try:result=fn(lib,payload,*args,**kwargs)
                except BudgetError as e:result={'ok':False,'msg':str(e)}
                except Exception as e:
                    e.billing=op.receipt()
                    raise
                return {**result,'billing':op.receipt()}
        return run
    return decorate


def attach(client,kind,lib):
    if getattr(client,'_budget_attached',False) or not hasattr(client,'_post'):return client
    original=client._post
    def post(url,payload):
        active=CURRENT.get();root=active.lib if active else lib
        op=active or Operation(root,'共享引擎',{})
        model=payload.get('model') or client.settings.llm_model
        price=rates(client.settings.llm_base_url,model)
        bound=_money(input_bound(payload),0,int(payload.get('max_tokens') or 4096),price)
        category='image' if op.label in ('辅助图搜索','生成示意图') else kind
        identifier=reserve(root,op.id,category,model,bound,op.metadata)
        # 网络失败保留预留金额；不猜供应商是否已产生费用。
        response=original(url,payload)
        settle(root,identifier,response,client.settings.llm_base_url)
        return response
    client._post=post;client._budget_attached=True
    return client
