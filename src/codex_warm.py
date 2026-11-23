import asyncio
import json
import os
import subprocess
import tempfile
import threading
import time
from codex_cli import SubscriptionError, raise_transport_error


_PREPARE_SECONDS = 15.0
_STANDBY_WAIT_SECONDS = 2.0


async def _spawn(executable, cwd, env):
    args = ['app-server', '--listen', 'stdio://']
    overrides = {
        'forced_login_method': 'chatgpt',
        'model_provider': 'openai',
        'approval_policy': 'never',
        'web_search': 'disabled',
        'model_max_output_tokens': 1600,
        **{f'features.{name}': False for name in (
            'shell_tool', 'multi_agent', 'apps', 'plugins', 'hooks', 'in_app_browser',
        )},
    }
    for key, value in overrides.items():
        args.extend(('-c', f'{key}={json.dumps(value)}'))
    options = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    return await asyncio.create_subprocess_exec(
        executable, *args, cwd=cwd, env=env, limit=4 * 1024 * 1024,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, **options,
    )


class _Session:
    def __init__(self, process, directory):
        self.process = process
        self.directory = directory
        self.thread_id = None
        self.request_id = 0
        self.cleanup = None
        self.inbox = asyncio.Queue(maxsize=32)
        self.reader = asyncio.create_task(self._read_stdout())

    async def _read_stdout(self):
        try:
            while line := await self.process.stdout.readline():
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    await self.inbox.put(message)
        except (OSError, ValueError):
            pass
        await self.inbox.put(None)

    async def write(self, message):
        self.process.stdin.write(json.dumps(message).encode('ascii') + b'\n')
        await self.process.stdin.drain()

    async def read(self):
        while True:
            message = await self.inbox.get()
            if message is None:
                raise RuntimeError('Codex transport closed')
            if 'id' in message and 'method' in message:
                await self.write({'id': message['id'], 'error': {
                    'code': -32601, 'message': 'Request unsupported',
                }})
                continue
            return message

    async def rpc(self, method, params):
        self.request_id += 1
        request_id = self.request_id
        await self.write({'id': request_id, 'method': method, 'params': params})
        while True:
            message = await self.read()
            if message.get('id') == request_id:
                if 'error' in message:
                    raise_transport_error(json.dumps(message['error']))
                if not isinstance(message.get('result'), dict):
                    raise RuntimeError('Codex request failed')
                return message['result']

    async def prepare(self, model):
        await self.rpc('initialize', {
            'clientInfo': {'name': 'codex-warm', 'version': '1.0'},
            'capabilities': {'experimentalApi': True},
        })
        await self.write({'method': 'initialized', 'params': {}})
        account = (await self.rpc('account/read', {'refreshToken': False})).get('account')
        if not isinstance(account, dict) or account.get('type') != 'chatgpt':
            raise RuntimeError('ChatGPT login unavailable')
        result = await self.rpc('thread/start', {
            'model': model, 'modelProvider': 'openai', 'serviceTier': 'default',
            'ephemeral': True, 'cwd': self.directory.name, 'sandbox': 'read-only',
            'approvalPolicy': 'never',
            'baseInstructions': 'You are a tutoring backend. Answer the user directly. Never use tools.',
            'config': {'web_search': 'disabled', 'model_max_output_tokens': 1600},
        })
        self.thread_id = result['thread']['id']
        if not isinstance(self.thread_id, str) or not self.thread_id:
            raise RuntimeError('Codex thread unavailable')

    async def answer(self, model, effort, prompt, image_paths):
        inputs = [{'type': 'text', 'text': prompt, 'text_elements': []}]
        inputs.extend({'type': 'localImage', 'path': path} for path in image_paths)
        result = await self.rpc('turn/start', {
            'threadId': self.thread_id, 'model': model, 'effort': effort, 'input': inputs,
        })
        turn_id = result['turn']['id']
        if not isinstance(turn_id, str) or not turn_id:
            raise RuntimeError('Codex turn unavailable')
        parts = []
        usage = {}
        while True:
            message = await self.read()
            params = message.get('params') or {}
            if params.get('threadId') != self.thread_id:
                continue
            method = message.get('method')
            if method == 'thread/tokenUsage/updated' and params.get('turnId') == turn_id:
                last = (params.get('tokenUsage') or {}).get('last') or {}
                if isinstance(last.get('inputTokens'), int) and isinstance(last.get('outputTokens'), int):
                    usage = {name: last[key] for key, name in (
                        ('inputTokens', 'input_tokens'), ('outputTokens', 'output_tokens'),
                        ('cachedInputTokens', 'cached_input_tokens'), ('reasoningOutputTokens', 'reasoning_output_tokens')
                    ) if isinstance(last.get(key), int)}
            elif method == 'item/completed' and params.get('turnId') == turn_id:
                item = params['item']
                if item.get('type') == 'agentMessage' and item.get('phase') in (None, 'final_answer'):
                    parts.append(item['text'])
            elif method == 'turn/completed' and params['turn'].get('id') == turn_id:
                answer = '\n'.join(parts).strip()
                if params['turn'].get('status') != 'completed':
                    raise_transport_error(json.dumps(params['turn'].get('error')))
                if not answer:
                    raise RuntimeError('Codex returned no completed answer')
                return answer, usage

    def stop(self):
        if self.cleanup is None:
            self.cleanup = asyncio.create_task(self._close())
        return self.cleanup

    async def _close(self):
        try:
            self.process.stdin.close()
            if self.process.returncode is None:
                # EOF lets app-server shut down its own helpers before a forced exit.
                try:
                    await asyncio.wait_for(self.process.wait(), timeout=1)
                except TimeoutError:
                    pass
                if self.process.returncode is None:
                    try:
                        self.process.kill()
                    except ProcessLookupError:
                        pass
            self.reader.cancel()
            await asyncio.gather(self.reader, return_exceptions=True)
            # Drain the remaining pipe data so the subprocess transport can reap.
            try:
                await asyncio.wait_for(self.process.stdout.read(), timeout=2)
                await asyncio.wait_for(self.process.wait(), timeout=2)
            except TimeoutError:
                pass
        finally:
            # Wake an answer or preparation coroutine waiting on the queue.
            while not self.inbox.empty():
                self.inbox.get_nowait()
            self.inbox.put_nowait(None)
            self.directory.cleanup()


class WarmPool:
    def __init__(self, executable, env_factory, model, effort):
        self.executable = executable
        self.env_factory = env_factory
        self.model = model
        self.effort = effort
        self._preparing = None
        self._opening = None
        self._standby = None
        self._active = None
        self._closing = None
        self._retiring = set()

    def _retire(self, session):
        task = session.stop()
        self._retiring.add(task)
        def finished(done):
            self._retiring.discard(done)
            if not done.cancelled():
                done.exception()
        task.add_done_callback(finished)

    async def start(self):
        if self._closing is None and self._standby is None and (
            self._preparing is None or self._preparing.done()
        ):
            self._preparing = asyncio.create_task(self._prepare())

    async def _prepare(self):
        directory = None
        session = None
        try:
            directory = tempfile.TemporaryDirectory(prefix='codex-warm-', ignore_cleanup_errors=True)
            env = {key: value for key, value in self.env_factory().items()
                   if key.upper() not in {'OPENAI_API_KEY', 'CODEX_API_KEY'}}
            # Track the spawn independently so cancellation during process creation
            # cannot discard the only handle to a child that has just started.
            spawning = asyncio.create_task(_spawn(self.executable, directory.name, env))
            started = time.monotonic()
            try:
                process = await asyncio.wait_for(asyncio.shield(spawning), _PREPARE_SECONDS)
            except (TimeoutError, asyncio.CancelledError):
                process = await spawning
                session = _Session(process, directory)
                directory = None
                return
            session = _Session(process, directory)
            directory = None
            self._opening = session
            if self._closing is None:
                remaining = _PREPARE_SECONDS - (time.monotonic() - started)
                await asyncio.wait_for(session.prepare(self.model), remaining)
                if self._closing is None and process.returncode is None:
                    self._standby, session = session, None
        except Exception:
            pass
        finally:
            try:
                if session is not None:
                    await asyncio.shield(session.stop())
                if directory is not None:
                    directory.cleanup()
            except Exception:
                pass
            finally:
                self._opening = None

    async def answer(self, prompt: str, image_paths: list[str], deadline: float, *, effort=None) -> tuple[str, dict] | None:
        if self._closing is not None or self._active is not None:
            return None
        if self._standby is None:
            await self.start()
            remaining = min(_STANDBY_WAIT_SECONDS, deadline - time.monotonic())
            if self._preparing is not None and remaining > 0:
                await asyncio.wait({self._preparing}, timeout=remaining)
        session = self._standby
        remaining = deadline - time.monotonic()
        if self._closing is not None or self._active is not None or session is None or remaining <= 0:
            return None
        self._standby = None
        if session.process.returncode is not None:
            self._retire(session)
            await self.start()
            return None
        self._active = session
        try:
            await self.start()
            return await asyncio.wait_for(
                session.answer(self.model, effort or self.effort, prompt, image_paths), remaining,
            )
        except TimeoutError:
            raise TimeoutError('Codex answer timed out') from None
        except SubscriptionError:
            raise
        except Exception:
            raise RuntimeError('Codex answer failed') from None
        finally:
            self._retire(session)
            if self._active is session:
                self._active = None

    async def close(self):
        if self._closing is None:
            self._closing = asyncio.create_task(self._close())
        await asyncio.shield(self._closing)

    async def _close(self):
        sessions = (self._standby, self._active, self._opening)
        self._standby = None
        tasks = list(self._retiring) + [session.stop() for session in sessions if session is not None]
        if self._preparing is not None:
            tasks.append(self._preparing)
        results = await asyncio.gather(*tasks, return_exceptions=True)
        if any(isinstance(result, BaseException) for result in results):
            raise RuntimeError('Codex transport cleanup failed')


class ReaderWarmPool:
    """Run the asynchronous pipe on one loop for the threaded HTTP service."""

    def __init__(self, executable, env_factory, model, effort):
        self.pool = WarmPool(executable, env_factory, model, effort)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name='reader-codex', daemon=True)
        self.lock = threading.Lock()
        self.closed = False

    def start(self):
        with self.lock:
            if self.closed or self.thread.is_alive():
                return
            self.thread.start()
            asyncio.run_coroutine_threadsafe(self.pool.start(), self.loop)

    def ready(self):
        standby = self.pool._standby
        return not self.closed and standby is not None and standby.process.returncode is None

    def answer(self, prompt, image_paths, deadline, *, effort=None):
        with self.lock:
            if self.closed or not self.thread.is_alive():
                return None
            future = asyncio.run_coroutine_threadsafe(
                self.pool.answer(prompt, image_paths, deadline, effort=effort), self.loop)
        try:
            return future.result(timeout=max(0, deadline - time.monotonic()) + 3)
        except TimeoutError:
            future.cancel()
            raise

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
        if self.thread.is_alive():
            try:
                asyncio.run_coroutine_threadsafe(self.pool.close(), self.loop).result(timeout=20)
            finally:
                self.loop.call_soon_threadsafe(self.loop.stop)
                self.thread.join(timeout=2)
        if not self.thread.is_alive():
            self.loop.close()
