"""Local AI choice and Windows-user encrypted DeepSeek credentials."""
from __future__ import annotations

import base64
import ctypes
from contextvars import ContextVar
from functools import wraps
import json
import os
from pathlib import Path
import threading
from urllib.parse import urlsplit

from ledger import atomic_write_json
import libroot

PROJECT = Path(__file__).resolve().parents[1]
LEGACY_ENV = PROJECT.parent / 'ppt-deepreader' / '.env'
LOCK = threading.RLock()
LIBRARY = ContextVar('learning_library_ai_config', default=None)
BACKENDS = ('codex', 'deepseek')
MODEL = 'deepseek-flash'
BASE_URL = 'https://api.deepseek.com'


class ConfigError(ValueError):
    pass


def library():
    import billing
    operation = billing.CURRENT.get()
    return operation.lib if operation else (LIBRARY.get() or libroot.resolve(str(PROJECT)))


def with_library(function):
    @wraps(function)
    def run(lib, *args, **kwargs):
        token = LIBRARY.set(str(lib))
        try:
            return function(lib, *args, **kwargs)
        finally:
            LIBRARY.reset(token)
    return run


def path(lib=None):
    return Path(lib or library()) / '_程序' / 'course-pipeline' / '.ai-settings.json'


def load(lib=None):
    try:
        data = json.loads(path(lib).read_text(encoding='utf-8'))
        if not isinstance(data, dict) or data.get('version') != 1 or data.get('backend') not in BACKENDS:
            raise ValueError('invalid settings')
        return data
    except FileNotFoundError:
        return {'version': 1, 'backend': 'codex'}
    except (OSError, ValueError) as exc:
        raise ConfigError('AI 设置暂不可读，请打开 AI 设置重新保存。') from exc


def _crypt(raw, decrypt=False):
    if os.name != 'nt':
        raise ConfigError('保存密钥需要 Windows 用户加密；也可设置 DEEPSEEK_API_KEY 环境变量。')

    class Blob(ctypes.Structure):
        _fields_ = [('size', ctypes.c_ulong), ('data', ctypes.POINTER(ctypes.c_ubyte))]

    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    # UI_FORBIDDEN: no interactive credential dialogs in a server worker.
    if decrypt:
        success = crypt.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target))
    else:
        success = crypt.CryptProtectData(ctypes.byref(source), 'Learning library DeepSeek', None, None, None, 1, ctypes.byref(target))
    if not success:
        raise ConfigError('本机密钥加密或解密失败，请用当前 Windows 用户重新保存密钥。')
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


def _env_file():
    try:
        lines = LEGACY_ENV.read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeError):
        return {}
    result = {}
    for line in lines:
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            result[key.strip()] = value.strip().strip('\"\'')
    return result


def credential(lib=None, data=None):
    data = load(lib) if data is None else data
    if data.get('deepseek_key_dpapi'):
        try:
            return _crypt(base64.b64decode(data['deepseek_key_dpapi'], validate=True), True).decode('utf-8'), '本机加密保存'
        except (ValueError, UnicodeError) as exc:
            raise ConfigError('本机密钥无法读取，请在 AI 设置重新保存。') from exc
    value = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if value and value != 'not-needed':
        return value, '环境变量 DEEPSEEK_API_KEY'
    legacy = _env_file()
    for source, values in [('环境变量', os.environ), ('精读器本机配置', legacy)]:
        key = values.get('DEEPSEEK_API_KEY', '').strip()
        if not key and urlsplit(values.get('LLM_BASE_URL', '')).hostname == 'api.deepseek.com':
            key = values.get('LLM_API_KEY', '').strip()
        if key and key != 'not-needed':
            return key, source
    credentials = Path(os.environ.get('DSH_CREDENTIALS_PATH') or Path.home() / '.dsh' / '.credentials.yaml')
    try:
        in_refs = False
        for line in credentials.read_text(encoding='utf-8').splitlines():
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            if not line[:1].isspace():
                in_refs = line.strip() == 'refs:'
            elif in_refs:
                name, _, value = line.strip().partition(':')
                if name == 'DEEPSEEK_API_KEY' and value.strip():
                    return value.strip().strip('\"\''), '既有 DeepSeek 凭据'
    except (OSError, UnicodeError):
        pass
    return '', '尚未配置'


def public(lib=None):
    error = ''
    try:
        data = load(lib)
    except ConfigError as exc:
        data, error = {'version': 1, 'backend': 'codex'}, str(exc)
    try:
        key, source = credential(lib, data)
        ready = bool(key)
    except ConfigError as exc:
        ready, source = False, str(exc)
    return {'backend': data['backend'], 'deepseek_model': MODEL,
            'deepseek_configured': ready, 'key_source': source, 'settings_error': error}


def save(lib, payload):
    with LOCK:
        try:
            data = load(lib)
        except ConfigError:
            # A deliberate save repairs unreadable settings; reads still fail closed.
            data = {'version': 1, 'backend': 'codex'}
        backend = payload.get('backend')
        if backend not in BACKENDS:
            raise ConfigError('请选择 GPT 订阅或 DeepSeek API。')
        key = str(payload.get('api_key') or '').strip()
        if key:
            if not 10 <= len(key) <= 512 or not key.isascii() or any(c.isspace() for c in key):
                raise ConfigError('密钥格式不正确，请重新粘贴完整的 DeepSeek API Key。')
            try:
                old_key = credential(lib, data)[0] if data.get('deepseek_key_dpapi') else ''
            except ConfigError:
                old_key = ''
            if key != old_key:
                data['deepseek_key_dpapi'] = base64.b64encode(_crypt(key.encode('utf-8'))).decode('ascii')
        if backend == 'deepseek' and not credential(lib, data)[0]:
            raise ConfigError('请先填入 DeepSeek API Key，再保存为默认来源。')
        data['backend'] = backend
        atomic_write_json(str(path(lib)), data)
    return {'ok': True, 'settings': public(lib)}
