"""订阅交接不联网、不调用模型；导入可追溯、重复与丢失恢复均不收费。"""
import base64
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJ=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(PROJ/'src'),str(PROJ/'vendor')]
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
import billing
import engine
import illustrations
import serve
import study
import subscription_images as S
import webimg

QUESTION='径向方向为什么不一样？'
ANSWER='径向向量从圆心指向质点。向心加速度指向圆心，二者方向相反。'


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        base=PROJ/'.debug'/'subscription-tests';base.mkdir(parents=True,exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base,ignore_cleanup_errors=True);self.addCleanup(self.tmp.cleanup)
        self.lib=self.tmp.name;self.root=Path(self.lib)/'sandbox';self.root.mkdir()
        self.env=patch.dict(os.environ,COURSE_LIB=self.lib);self.env.start();self.addCleanup(self.env.stop)
        self.lesson='sandbox:s:s:survey'
        study.append_ladder(str(self.root),self.lesson,2,QUESTION,ANSWER,tid='t')
        self.payload={'course':'sandbox','lesson':self.lesson,'page':2,'tid':'t','concept':QUESTION,
                      'manual':True,'answer_key':hashlib.sha1(ANSWER.encode()).hexdigest()}
        self.network=patch('urllib.request.urlopen',side_effect=AssertionError('no network in subscription flow'))
        self.network.start();self.addCleanup(self.network.stop)
        self.model=patch.object(engine,'client',side_effect=AssertionError('no paid model in subscription flow'))
        self.model.start();self.addCleanup(self.model.stop)

    def png(self):
        from PIL import Image
        out=io.BytesIO();Image.new('RGB',(400,300),'white').save(out,format='PNG');return out.getvalue()

    def call(self,mode,**extra):
        return serve.find_question_image(self.lib,{**self.payload,'mode':mode,**extra})

    def test_prepare_is_current_question_only_and_has_no_generation_or_api_cost(self):
        one=self.call('subscription');two=self.call('subscription')
        self.assertTrue(one['ok']);self.assertEqual(one['images'],[])
        self.assertIn(QUESTION,one['prompt']);self.assertIn(ANSWER,one['prompt'])
        self.assertIn('禁止切换到API',one['prompt']);self.assertIn('额度不足就停止',one['prompt'])
        self.assertIn('尚未生成',one['msg']);self.assertIn('以普通 Chat 界面显示为准',one['quota_note'])
        self.assertIn('不要切换到Work或Codex',one['prompt'])
        self.assertEqual(one['prompt'],two['prompt'])
        self.assertEqual(one['billing']['calls'],0);self.assertEqual(one['billing']['new_amount_yuan'],0)
        self.assertFalse(billing.path(self.lib).exists());self.assertFalse((self.root/'.ledger/webimg.json').exists())

    def test_import_persists_one_image_and_replay_is_byte_identical(self):
        raw=self.png();url='data:image/png;base64,'+base64.b64encode(raw).decode()
        one=self.call('import-subscription',data_url=url)
        self.assertTrue(one['ok']);self.assertEqual(len(one['images']),1)
        image=one['images'][0];self.assertEqual(image['sha1'],hashlib.sha1(raw).hexdigest())
        self.assertEqual(image['origin'],'subscription_user_import_unverified')
        self.assertIn('用户导入',image['author']);self.assertEqual(one['billing']['calls'],0)
        before={p:p.read_bytes() for p in (self.root/'.ledger').glob('*.json')}
        two=self.call('import-subscription',data_url=url)
        self.assertTrue(two['cached']);self.assertEqual(two['images'],one['images'])
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        thread=study.threads_of(str(self.root),self.lesson)[0]
        self.assertEqual(len(thread['turns'][0]['images']),1)
        self.assertEqual(thread['turns'][0]['images'][0]['origin'],'subscription_user_import_unverified')
        asset=Path(webimg.web_dir(str(self.root)))/(image['sha1']+'.png');asset.unlink()
        self.assertTrue(illustrations.rebuild_asset(str(self.root),image['sha1']))
        self.assertEqual(asset.read_bytes(),raw)
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_rejects_wrong_answer_or_question_before_import(self):
        url='data:image/png;base64,'+base64.b64encode(self.png()).decode()
        for extra in ({'answer_key':'not-current'},{'concept':'another question'},{'page':3}):
            reply=self.call('import-subscription',data_url=url,**extra)
            self.assertFalse(reply['ok']);self.assertEqual(reply['billing']['calls'],0)
        self.assertFalse((self.root/'.ledger/webimg.json').exists())

    def test_rejects_svg_corrupt_or_oversize_import(self):
        for data in ('data:image/svg+xml;base64,PHN2Zy8+', 'data:image/png;base64,!!!!',
                     'data:image/png;base64,'+('A'*(S.MAX_BYTES*4//3+201))):
            with self.assertRaises(ValueError):S.import_image(str(self.root),QUESTION,ANSWER,data)
        self.assertFalse((self.root/'.ledger/webimg.json').exists())

    def test_legacy_gpt_mode_prepares_chat_without_spending(self):
        reply=self.call('gpt')
        self.assertTrue(reply['ok']);self.assertTrue(reply['handoff']);self.assertIn('普通 Chat',reply['prompt'])
        self.assertEqual(reply['billing']['calls'],0)
        with self.assertRaises(billing.BudgetError):billing.rates('https://api.openai.com/v1','gpt-image-2')


if __name__=='__main__':unittest.main(verbosity=2)
