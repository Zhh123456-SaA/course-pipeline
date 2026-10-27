"""费用与20元闸门；只用临时账本及假传输，绝不调用付费模型。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
from types import SimpleNamespace
from unittest.mock import patch

PROJ=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJ/'src'))
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
import billing as B


def reserve_in_process(lib):
    try:B.reserve(lib,'qid','text','deepseek-flash',12_000_000,{});return True
    except B.BudgetError:return False


class BillingTests(unittest.TestCase):
    def setUp(self):
        base=PROJ/'.debug'/'billing-tests';base.mkdir(parents=True,exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base,ignore_cleanup_errors=True)
        self.lib=self.tmp.name
        self.env=patch.dict(os.environ,COURSE_LIB=self.lib);self.env.start()
        self.addCleanup(self.env.stop);self.addCleanup(self.tmp.cleanup)

    def client(self,reply=None,fail=False):
        self.calls=0
        def post(url,payload):
            self.calls+=1
            if fail:raise TimeoutError('synthetic transport failure')
            return reply or {'model':'deepseek-flash','usage':{'prompt_tokens':1000,
                'prompt_cache_hit_tokens':200,'completion_tokens':100,'total_tokens':1100}}
        return B.attach(SimpleNamespace(_post=post,settings=SimpleNamespace(
            llm_base_url='https://api.deepseek.com',llm_model='deepseek-flash')),'text',self.lib)

    def payload(self):
        return {'model':'deepseek-flash','messages':[{'role':'user','content':'解释速度梯度'}],'max_tokens':100}

    def test_records_returned_usage_and_cache_separately(self):
        with B.operation(self.lib,'问答',{'lesson':'course:s:s:survey','tid':'page:p1'}) as op:
            self.client()._post('https://api.deepseek.com/chat/completions',self.payload())
        r=op.receipt()
        self.assertAlmostEqual(r['amount_yuan'],.002408)
        self.assertEqual(r['calls'],1);self.assertEqual(r['uncertain_calls'],0)
        self.assertEqual(r['components'][0]['kind'],'text')

    def test_empty_read_is_free_and_does_not_create_a_ledger(self):
        self.assertEqual(B.status(self.lib)['limit_yuan'],20)
        self.assertEqual(B.status(self.lib)['used_yuan'],0)
        self.assertFalse(B.path(self.lib).exists())

    def test_blocks_before_transport_and_parallel_reservations_share_limit(self):
        def attempt(_):
            try:return B.reserve(self.lib,'qid','text','deepseek-flash',12_000_000,{})
            except B.BudgetError:return None
        with ThreadPoolExecutor(max_workers=4) as pool:result=list(pool.map(attempt,range(4)))
        self.assertEqual(sum(x is not None for x in result),1)
        self.assertEqual(B.status(self.lib)['used_yuan'],12)
        with self.assertRaises(B.BudgetError):B.reserve(self.lib,'x','text','deepseek-flash',9_000_000,{})

    def test_failure_keeps_conservative_reservation_and_no_fake_zero(self):
        with B.operation(self.lib,'问答',{}) as op:
            with self.assertRaises(TimeoutError):self.client(fail=True)._post('https://api.deepseek.com/chat/completions',self.payload())
        self.assertGreater(op.receipt()['amount_yuan'],0)
        self.assertEqual(op.receipt()['uncertain_calls'],1)

    def test_separate_processes_share_the_same_monthly_limit(self):
        with multiprocessing.get_context('spawn').Pool(3) as pool:
            results=pool.map(reserve_in_process,[self.lib]*3)
        self.assertEqual(sum(results),1);self.assertEqual(B.status(self.lib)['used_yuan'],12)

    def test_missing_usage_keeps_reserved_amount(self):
        with B.operation(self.lib,'问答',{}) as op:
            self.client(reply={'model':'deepseek-flash'})._post('https://api.deepseek.com/chat/completions',self.payload())
        self.assertGreater(op.receipt()['amount_yuan'],0)
        self.assertEqual(op.receipt()['uncertain_calls'],1)

    def test_unknown_model_or_provider_never_reaches_transport(self):
        for model,host in [('unknown-model','https://api.deepseek.com'),('deepseek-flash','https://unknown.invalid')]:
            client=self.client();client.settings.llm_model=model;client.settings.llm_base_url=host
            payload=self.payload();payload['model']=model
            with self.assertRaises(B.BudgetError):client._post(host+'/chat/completions',payload)
            self.assertEqual(self.calls,0)

    def test_existing_receipt_join_and_read_are_idempotent(self):
        with B.operation(self.lib,'问答',{'lesson':'course:s:s:survey','tid':'page:p1'}) as op:
            self.client()._post('https://api.deepseek.com/chat/completions',self.payload())
        before=B.path(self.lib).read_bytes()
        self.assertEqual(B.receipts(self.lib)[op.id]['amount_yuan'],op.receipt()['amount_yuan'])
        B.status(self.lib);B.receipts(self.lib)
        self.assertEqual(before,B.path(self.lib).read_bytes())

    def test_opening_balance_reduces_budget_and_never_erases_recorded_usage(self):
        B.set_opening(self.lib,{'amount':'19.999','confirmed':True})
        client=self.client()
        with self.assertRaises(B.BudgetError):client._post('https://api.deepseek.com/chat/completions',self.payload())
        self.assertEqual(self.calls,0)
        before=B.path(self.lib).read_bytes()
        B.set_opening(self.lib,{'amount':'19.999','confirmed':True})
        self.assertEqual(before,B.path(self.lib).read_bytes())
        self.assertTrue(B.status(self.lib)['opening_confirmed'])
        with self.assertRaises(ValueError):B.set_opening(self.lib,{'amount':'nan','confirmed':True})

    def test_shared_engine_records_raw_transport_usage(self):
        import engine
        engine._ensure_path()
        configuration=SimpleNamespace(llm_base_url='https://api.deepseek.com',llm_model='deepseek-flash',
            llm_temperature=0,llm_max_tokens=100,llm_retries=0)
        response={'model':'deepseek-flash','choices':[{'finish_reason':'stop','message':{'content':'方向由坐标定义。'}}],
            'usage':{'prompt_tokens':1000,'prompt_cache_hit_tokens':200,'completion_tokens':100,'total_tokens':1100}}
        with patch.object(engine,'settings',return_value=configuration),patch('src.llm.LLMClient._post',return_value=response) as transport:
            with B.operation(self.lib,'问答',{}) as op:text,meta=engine.chat('system','question',max_tokens=100,backend='api')
        self.assertIn('方向',text);self.assertEqual(meta['usage'],response['usage'])
        self.assertEqual(transport.call_count,1);self.assertAlmostEqual(op.receipt()['amount_yuan'],.002408)

    def test_error_after_a_charged_call_retains_its_receipt(self):
        @B.tracked('问答')
        def fail(lib,payload):
            self.client()._post('https://api.deepseek.com/chat/completions',self.payload())
            raise ValueError('synthetic parse failure')
        with self.assertRaises(ValueError) as caught:fail(self.lib,{})
        self.assertGreater(caught.exception.billing['amount_yuan'],0)

    def test_repeated_same_question_keeps_cumulative_cost_in_history(self):
        import serve,study,engine
        root=Path(self.lib)/'sandbox';root.mkdir()
        payload={'course':'sandbox','lesson':'sandbox:s:s:survey','page':1,'tid':'t','question':'方向为什么相反？'}
        def chat(*args,**kwargs):
            self.client()._post('https://api.deepseek.com/chat/completions',self.payload())
            return '径向向外，向心加速度向内，二者方向相反。',{}
        with patch.object(engine,'available',return_value=(True,'fixture')),patch.object(engine,'chat',side_effect=chat), \
             patch.object(serve,'read_region',return_value={'ok':False,'msg':'fixture'}),patch.dict(serve._SESSIONS,{},clear=True):
            one=serve.ask_once(self.lib,payload);two=serve.ask_once(self.lib,payload)
        self.assertTrue(one['ok']);self.assertTrue(two['ok'])
        self.assertEqual(one['billing']['id'],two['billing']['id'])
        self.assertAlmostEqual(two['billing']['amount_yuan'],2*one['billing']['amount_yuan'])
        self.assertAlmostEqual(two['billing']['new_amount_yuan'],one['billing']['amount_yuan'])
        rows=study.ladder_of(str(root),payload['lesson']);self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['billing_id'],two['billing']['id'])

    def test_month_boundary_and_unresolved_inflight_still_reserves_money(self):
        with patch.object(B,'month',return_value='2026-10'):B.reserve(self.lib,'old','text','deepseek-flash',19_000_000,{})
        with patch.object(B,'month',return_value='2026-11'):
            self.assertEqual(B.status(self.lib)['used_yuan'],0)
            B.reserve(self.lib,'new','text','deepseek-flash',2_000_000,{})
            self.assertEqual(B.status(self.lib)['used_yuan'],2)


if __name__=='__main__':unittest.main(verbosity=2)
