"""One bounded request to the official DeepSeek API; no paid retries or fallback."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace
import time
import urllib.request

import ai_config
import billing


class ResponseError(RuntimeError):
    pass


class Client:
    def __init__(self, lib=None):
        self.lib = lib or ai_config.library()
        self.key, _source = ai_config.credential(self.lib)
        if not self.key:
            raise ai_config.ConfigError('请打开 AI 设置，填入 DeepSeek API Key。')
        self.settings = SimpleNamespace(llm_base_url=ai_config.BASE_URL, llm_model=ai_config.MODEL, llm_retries=0)
        billing.attach(self, 'text', self.lib)

    def _post(self, url, payload):
        if url != ai_config.BASE_URL + '/chat/completions':
            raise ai_config.ConfigError('DeepSeek 密钥只允许发送到官方接口。')
        request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.key}, method='POST')
        # Do not follow a redirect carrying an Authorization header to a different host.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=180) as response:
            return json.loads(response.read().decode('utf-8'))

    def chat(self, system, user, *, max_tokens=4096, images=(), json_mode=False, **kwargs):
        content = [{'type': 'text', 'text': user}]
        for value in images or ():
            raw = value[1] if isinstance(value, tuple) else value
            raw = raw if isinstance(raw, bytes) else Path(raw).read_bytes()
            # Keep uploads bounded and canonical; never accept remote URLs.
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as picture:
                picture = picture.convert('RGB')
                picture.thumbnail((2000, 2000))
                output = io.BytesIO()
                picture.save(output, format='JPEG', quality=90)
            content.append({'type': 'image_url', 'image_url': {
                'url': 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode('ascii')}})
        payload = {'model': ai_config.MODEL, 'messages': [
            {'role': 'system', 'content': system}, {'role': 'user', 'content': content if images else user}],
            'max_tokens': max_tokens, 'thinking': {'type': 'disabled'}, 'stream': False}
        if json_mode:
            payload['messages'][0]['content'] += '\n请只返回一个完整 JSON 对象。'
            payload['response_format'] = {'type': 'json_object'}
        started = time.monotonic()
        response = self._post(ai_config.BASE_URL + '/chat/completions', payload)
        choice = (response.get('choices') or [{}])[0]
        text = (choice.get('message') or {}).get('content')
        finish = choice.get('finish_reason')
        if finish == 'length':
            raise ResponseError('DeepSeek 回答被截断，未自动重试；请缩小问题范围后再试。')
        if finish != 'stop' or not isinstance(text, str) or not text.strip():
            raise ResponseError('DeepSeek 未返回完整回答；问题已保留，请稍后主动重试。')
        return SimpleNamespace(text=text.strip(), model=response.get('model') or ai_config.MODEL,
            usage=response.get('usage') or {}, finish_reason=finish, truncated=False,
            elapsed_s=round(time.monotonic() - started, 3))
