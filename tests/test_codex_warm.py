import asyncio
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from codex_warm import WarmPool


class FakeProcess:
    def __init__(self, number, cwd, *, login=True, respond=True):
        self.thread_id = f'thread-{number}'
        self.cwd = Path(cwd)
        self.login = login
        self.respond = respond
        self.returncode = None
        self.calls = []
        self.stdout = asyncio.StreamReader()
        self.stdin = self
        self.submitted = asyncio.Event()

    def emit(self, message):
        self.stdout.feed_data(json.dumps(message).encode() + b'\n')

    def write(self, data):
        request = json.loads(data)
        self.calls.append(request)
        if 'id' not in request or 'method' not in request:
            return
        method = request['method']
        result = {}
        if method == 'account/read':
            result = {'account': {'type': 'chatgpt'} if self.login else None}
        elif method == 'thread/start':
            result = {'thread': {'id': self.thread_id}}
        elif method == 'turn/start':
            self.submitted.set()
            result = {'turn': {'id': 'real'}}
        self.emit({'id': request['id'], 'result': result})
        if method == 'turn/start' and self.respond:
            for turn_id, phase, text in (
                ('other', 'final_answer', 'wrong turn'),
                ('real', 'commentary', 'ignored'),
                ('real', 'final_answer', self.thread_id),
            ):
                self.emit({'method': 'item/completed', 'params': {
                    'threadId': self.thread_id, 'turnId': turn_id,
                    'item': {'type': 'agentMessage', 'phase': phase, 'text': text},
                }})
            self.emit({'method': 'turn/completed', 'params': {
                'threadId': self.thread_id, 'turn': {'id': 'real', 'status': 'completed'},
            }})

    async def drain(self):
        pass

    def close(self):
        pass

    def kill(self):
        self.returncode = -1
        self.stdout.feed_eof()

    async def wait(self):
        return self.returncode

    def turns(self):
        return [call['params'] for call in self.calls if call.get('method') == 'turn/start']


class WarmPoolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.processes = []
        self.login = True
        self.respond = True
        self.spawn_gate = None
        self.spawn_entered = asyncio.Event()
        self.patch = patch('codex_warm._spawn', self.spawn)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.pool = WarmPool('codex', lambda: {'openai_api_key': 'unused'}, 'model', 'high')
        self.addAsyncCleanup(self.pool.close)

    async def spawn(self, executable, cwd, env):
        self.assertNotIn('openai_api_key', env)
        self.spawn_entered.set()
        if self.spawn_gate is not None:
            await self.spawn_gate.wait()
        process = FakeProcess(len(self.processes), cwd, login=self.login, respond=self.respond)
        self.processes.append(process)
        return process

    async def prepare(self):
        await asyncio.gather(self.pool.start(), self.pool.start())
        await asyncio.wait_for(asyncio.shield(self.pool._preparing), 2)

    async def test_empty_standby_then_isolated_questions(self):
        await self.prepare()
        self.assertEqual(len(self.processes), 1)
        first = self.processes[0]
        self.assertEqual(first.turns(), [])
        image = str(first.cwd / 'page.png')
        answer = await self.pool.answer('first', [image], time.monotonic() + 2, effort='medium')
        self.assertEqual(answer, (first.thread_id, {}))
        self.assertEqual(first.turns(), [{
            'threadId': first.thread_id, 'model': 'model', 'effort': 'medium',
            'input': [{'type': 'text', 'text': 'first', 'text_elements': []},
                      {'type': 'localImage', 'path': image}],
        }])
        await asyncio.gather(*self.pool._retiring)
        self.assertFalse(first.cwd.exists())
        await self.prepare()
        second = self.processes[1]
        self.assertEqual(second.turns(), [])
        self.assertEqual(await self.pool.answer('second', [], time.monotonic() + 2), (second.thread_id, {}))
        self.assertEqual(len(first.turns()), 1)
        self.assertEqual(len(second.turns()), 1)
        self.assertEqual(second.turns()[0]['input'][0]['text'], 'second')
        self.assertEqual(second.turns()[0]['effort'], 'high')

    async def test_preparation_failure_allows_retry(self):
        self.login = False
        await self.prepare()
        self.assertIsNone(await self.pool.answer('private', [], time.monotonic() + 2))
        self.assertTrue(all(not process.turns() for process in self.processes))
        self.login = True
        await self.prepare()
        answer, _ = await self.pool.answer('retry', [], time.monotonic() + 2)
        self.assertEqual(answer,
                         self.processes[-2].thread_id if self.processes[-1].turns() == [] else self.processes[-1].thread_id)

    async def test_timeout_does_not_replay(self):
        self.respond = False
        await self.prepare()
        with self.assertRaisesRegex(TimeoutError, 'Codex answer timed out'):
            await self.pool.answer('private', [], time.monotonic() + 0.15)
        self.assertEqual(sum(len(process.turns()) for process in self.processes), 1)
        await asyncio.gather(*self.pool._retiring)
        self.assertFalse(self.processes[0].cwd.exists())

    async def test_completed_answer_is_returned_before_child_cleanup(self):
        await self.prepare()
        session = self.pool._standby
        original_close = session._close
        release = asyncio.Event()
        async def slow_close():
            await release.wait()
            await original_close()
        with patch.object(session, '_close', slow_close):
            try:
                answer, _ = await asyncio.wait_for(
                    self.pool.answer('test', [], time.monotonic() + 2), timeout=1)
                self.assertEqual(answer, self.processes[0].thread_id)
            finally:
                release.set()
            await asyncio.gather(*self.pool._retiring)

    async def test_close_during_spawn(self):
        self.spawn_gate = asyncio.Event()
        await self.pool.start()
        await asyncio.wait_for(self.spawn_entered.wait(), 2)
        closing = asyncio.create_task(self.pool.close())
        await asyncio.sleep(0)
        await self.pool.start()
        self.spawn_gate.set()
        await asyncio.wait_for(asyncio.gather(closing, self.pool.close()), 2)
        self.assertEqual(len(self.processes), 1)
        process = self.processes[0]
        self.assertEqual(process.calls, [])
        self.assertEqual(process.returncode, -1)
        self.assertFalse(process.cwd.exists())
        self.assertIsNone(await self.pool.answer('after close', [], time.monotonic() + 2))

    async def test_close_during_answer(self):
        self.respond = False
        await self.prepare()
        first = self.processes[0]
        answering = asyncio.create_task(self.pool.answer('private', [], time.monotonic() + 2))
        await asyncio.wait_for(first.submitted.wait(), 2)
        await self.pool.close()
        with self.assertRaisesRegex(RuntimeError, 'Codex answer failed'):
            await answering
        self.assertEqual(sum(len(process.turns()) for process in self.processes), 1)
        self.assertTrue(all(not process.cwd.exists() for process in self.processes))


if __name__ == '__main__':
    unittest.main()
