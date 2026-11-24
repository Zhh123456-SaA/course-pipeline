"""本机视频笔记适配：导入可追溯字幕，显式关联页与真实时间段。"""
from __future__ import annotations

import hashlib
import math
import re
import threading
from pathlib import Path
from urllib.parse import urlencode

from ledger import atomic_write_json, content_hash, load_json, sha256_file
import selfstudy

LOCK = threading.RLock()
KINDS = {'teacher': '教师回放', 'produced': '后制讲解', 'online': '其他课程', 'unknown': '来源待确认'}
_HASH_CACHE = {}


def _fingerprint(path):
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with LOCK:
        if key not in _HASH_CACHE:
            _HASH_CACHE[key] = sha256_file(str(path))
            if len(_HASH_CACHE) > 32:
                first = next(iter(_HASH_CACHE))
                del _HASH_CACHE[first]
        return _HASH_CACHE[key]


def _json(path, limit=4 * 1024 * 1024):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError('材料不存在或过大，请先在视频笔记中完成准备')
    value = load_json(str(path))
    if not isinstance(value, dict):
        raise ValueError('材料记录格式不正确')
    return value


def workbench(lib):
    cfg = load_json(str(Path(lib) / '.video-notes.json'), {})
    value = cfg.get('workbench')
    if not isinstance(value, str) or not value:
        raise ValueError('尚未连接视频笔记工作台，请先填写本机工作台文件夹')
    root = Path(value).resolve()
    if not (root / 'data' / 'jobs').is_dir():
        raise ValueError('视频笔记工作台目录不可用')
    return root


def configure(lib, payload):
    value = payload.get('workbench')
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError('请填写本机视频笔记工作台的完整文件夹路径')
    root = Path(value).resolve()
    if not (root / 'data' / 'jobs').is_dir() or not (root / 'worker.py').is_file():
        raise ValueError('这不是可读取的视频笔记工作台目录')
    cfg = {'version': 1, 'workbench': str(root)}
    with LOCK:
        target = Path(lib) / '.video-notes.json'
        if load_json(str(target), {}) != cfg:
            atomic_write_json(str(target), cfg)
    return {'ok': True, 'msg': '已连接本机视频笔记；没有生成或上传材料'}


def job_dir(lib, jid):
    if not isinstance(jid, str) or not re.fullmatch('[a-f0-9]{32}', jid):
        raise ValueError('视频任务编号不正确')
    return selfstudy.contained(workbench(lib), 'data', 'jobs', jid)


def jobs(lib, _payload=None):
    try:
        root = workbench(lib)
    except ValueError as exc:
        return {'ok': True, 'connected': False, 'jobs': [], 'msg': str(exc)}
    out = []
    for path in sorted((root / 'data' / 'jobs').glob('*/materials.json')):
        if not re.fullmatch('[a-f0-9]{32}', path.parent.name):
            continue
        try:
            material, job = _json(path), _json(path.parent / 'job.json')
            if job.get('owner') or job.get('sample'):
                continue  # 密钥隔离任务与既有样例不作为当前用户的学习材料。
            segments = _segments(material)
            if not segments:
                continue
            out.append({'id': path.parent.name, 'title': str(job.get('title') or '未命名讲解')[:160],
                        'start': min(s['start'] for s in segments),
                        'end': max(s['end'] for s in segments), 'segments': len(segments)})
        except (ValueError, OSError, TypeError, KeyError):
            continue
    return {'ok': True, 'connected': True, 'jobs': out}


def _seconds(value):
    if isinstance(value, bool):
        raise ValueError('请输入有效时间（秒）')
    try:
        value = float(value)
    except (ValueError, TypeError):
        raise ValueError('请输入有效时间（秒）') from None
    if not math.isfinite(value) or value < 0:
        raise ValueError('时间必须是非负的有限秒数')
    return value


def _segments(material):
    out = []
    for i, row in enumerate(material.get('segments') or []):
        if not isinstance(row, dict) or row.get('start') is None or row.get('end') is None:
            continue
        try:
            start, end = _seconds(row['start']), _seconds(row['end'])
        except ValueError:
            continue
        text = str(row.get('text') or '').strip()
        if end > start and text:
            out.append({'id': f's{i + 1}', 'start': start, 'end': end, 'text': text[:12000]})
    return out


def ledger_path(root):
    return str(selfstudy.contained(root, '.ledger', 'video_materials.json'))


def _load(root):
    return load_json(ledger_path(root), {'version': 1, 'materials': {}, 'bindings': {}})


def _source_media(lib, jid):
    directory = job_dir(lib, jid)
    job = _json(directory / 'job.json')
    if job.get('owner'):
        raise ValueError('本入口只连接网页中本人准备的材料，不能读取密钥隔离任务')
    identifier = (job.get('request') or {}).get('video')
    if not isinstance(identifier, str) or not re.fullmatch('[a-f0-9]{32}', identifier):
        raise ValueError('这份材料没有可回放的本机视频')
    uploads = selfstudy.contained(workbench(lib), 'data', 'uploads')
    meta = _json(selfstudy.contained(uploads, identifier + '.json'))
    if meta.get('kind') != 'video' or meta.get('owner'):
        raise ValueError('本机视频类型或来源不匹配')
    stored = meta.get('stored')
    if not isinstance(stored, str) or Path(stored).name != stored:
        raise ValueError('本机视频路径不正确')
    path = selfstudy.contained(uploads, stored)
    if not path.is_file() or path.suffix.lower() not in {'.mp4', '.m4v', '.webm', '.mov', '.mkv', '.bin'}:
        raise ValueError('本机回放不可用，请回视频笔记检查原材料')
    return path


def attach(lib, payload):
    root, stem, page, _ = selfstudy.page_context(lib, payload)
    jid, kind = payload.get('job_id'), payload.get('source_kind')
    if kind not in KINDS:
        raise ValueError('请选择教师回放、后制讲解、其他课程或来源待确认')
    directory = job_dir(lib, jid)
    job, raw = _json(directory / 'job.json'), _json(directory / 'materials.json')
    if job.get('owner') or job.get('sample'):
        raise ValueError('不能把密钥隔离任务或样例作为本页真实材料')
    segments = _segments(raw)
    if not segments:
        raise ValueError('材料没有有效字幕起止时间，不能伪造片段定位')
    start, end = _seconds(payload.get('start')), _seconds(payload.get('end'))
    if end <= start or end - start > 1200:
        raise ValueError('每个关联片段应为正时长且不超过20分钟')
    if start < min(s['start'] for s in segments) - .05 or end > max(s['end'] for s in segments) + .05:
        raise ValueError('片段超出已准备的字幕时间范围')
    selected = [s for s in segments if s['end'] > start and s['start'] < end]
    if not selected:
        raise ValueError('这段时间没有可引用的字幕')
    transcript_hash = content_hash(segments)
    mid = hashlib.sha256(f'{jid}:{transcript_hash}'.encode()).hexdigest()[:24]
    media_sha, playable = '', False
    try:
        media = _source_media(lib, jid)
    except ValueError:
        pass
    else:
        media_sha = _fingerprint(media)
        recorded = job.get('source_sha256')
        if recorded and recorded != media_sha:
            raise ValueError('原视频指纹与准备任务不一致')
        playable = True
    frames = []
    for frame in (raw.get('frames') or [])[:40]:
        if not isinstance(frame, dict) or not re.fullmatch(r'[A-Za-z0-9_-]+\.(?:jpg|jpeg|png)', str(frame.get('id') or '')):
            continue
        try:
            at = _seconds(frame.get('start'))
        except ValueError:
            continue
        if start <= at < end:
            source = selfstudy.contained(directory, 'frames', frame['id'])
            if source.is_file() and source.stat().st_size < 4 * 1024 * 1024:
                frames.append({'id': frame['id'], 'start': at, 'sha256': sha256_file(str(source))})
    bid = content_hash({'stem': stem, 'page': page, 'material': mid, 'start': start, 'end': end, 'kind': kind})[:24]
    binding = {'id': bid, 'stem': stem, 'page': page, 'material': mid, 'start': start, 'end': end,
               'source_kind': kind, 'alignment': 'user_selected_unverified', 'frames': frames}
    with LOCK:
        data = _load(root)
        material = {'id': mid, 'job_id': jid, 'title': str(job.get('title') or '视频讲解')[:160],
                    'sha256': media_sha, 'transcript_sha256': transcript_hash,
                    'transcript_status': 'provided_or_automatic_unverified', 'segments': segments}
        if data['bindings'].get(bid) == binding and data['materials'].get(mid) == material:
            return {'ok': True, 'duplicate': True, 'id': bid, 'playable': playable}
        data['materials'][mid], data['bindings'][bid] = material, binding
        atomic_write_json(ledger_path(root), data)
    return {'ok': True, 'duplicate': False, 'id': bid, 'playable': playable}


def page_clips(lib, payload):
    root, stem, page, _ = selfstudy.page_context(lib, payload)
    data, clips = _load(root), []
    for row in data['bindings'].values():
        if row['stem'] != stem or row['page'] != page:
            continue
        mat = data['materials'].get(row['material'])
        if not mat:
            continue
        try:
            _source_media(lib, mat['job_id'])
            playable = True
        except (ValueError, OSError):
            playable = False
        selected = [s for s in mat['segments'] if s['end'] > row['start'] and s['start'] < row['end']]
        base = {'course': payload['course'], 'material': mat['id']}
        clips.append({**row, 'title': mat['title'], 'source_label': KINDS[row['source_kind']],
                      'transcript_status': mat['transcript_status'], 'segments': selected,
                      'playable': playable,
                      'url': '/api/study-video-media?' + urlencode(base),
                      'frames': [{**f, 'url': '/api/study-video-frame?' + urlencode({**base, 'frame': f['id']})}
                                 for f in row.get('frames', [])]})
    return sorted(clips, key=lambda x: (x['title'], x['start']))


def detach(lib, payload):
    root, stem, page, _ = selfstudy.page_context(lib, payload)
    with LOCK:
        data = _load(root)
        row = data['bindings'].get(payload.get('binding_id'))
        if row and (row['stem'] != stem or row['page'] != page):
            raise ValueError('这个关联不属于当前课件页')
        if row:
            del data['bindings'][row['id']]
            atomic_write_json(ledger_path(root), data)
    return {'ok': True}


def question_context(lib, payload):
    try:
        clips = page_clips(lib, payload)
    except (ValueError, OSError, KeyError):
        return ''
    blocks = []
    for c in clips[:4]:
        text = '\n'.join(f"[{s['start']}–{s['end']}秒] {s['text']}" for s in c['segments'])[:3000]
        blocks.append(f"【{c['source_label']}：{c['title']}；用户关联，匹配待核实；字幕未人工校正】\n{text}")
    return '\n'.join(blocks)[:10000]


def asset(lib, course, mid, frame=''):
    root = selfstudy.course_dir(lib, course)
    if not isinstance(mid, str) or not re.fullmatch('[a-f0-9]{24}', mid):
        raise ValueError('材料编号不正确')
    data = _load(root)
    mat = data['materials'].get(mid)
    if not mat:
        raise ValueError('这门课没有该视频材料')
    if frame:
        refs = [f for row in data['bindings'].values() if row['material'] == mid for f in row.get('frames', [])]
        found = next((f for f in refs if f['id'] == frame), None)
        if not found:
            raise ValueError('画面未关联到该课程')
        path = selfstudy.contained(job_dir(lib, mat['job_id']), 'frames', frame)
        if sha256_file(str(path)) != found['sha256']:
            raise ValueError('画面已改变，请重新核对来源')
        return path
    path = _source_media(lib, mat['job_id'])
    if not mat.get('sha256') or _fingerprint(path) != mat['sha256']:
        raise ValueError('原视频已改变，不能继续按旧字幕回放；请重新核对来源')
    return path


def send_asset(handler, lib, query, *, frame=False):
    """支持视频定位的单区间 Range；路由不接受任意文件路径。"""
    val = lambda k: (query.get(k) or [''])[0]
    path = asset(lib, val('course'), val('material'), val('frame') if frame else '')
    import mimetypes
    mime = mimetypes.guess_type(path.name)[0] or ('image/jpeg' if frame else 'video/mp4')
    if not frame and path.suffix == '.bin':
        mime = 'video/mp4'
    return send_file(handler, path, mime)


def send_file(handler, path, mime, *, extra_headers=None):
    """Stream an already resolved local asset, including browser Range requests."""
    size = path.stat().st_size
    start, end, status = 0, size - 1, 200
    raw = handler.headers.get('Range')
    if raw:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', raw)
        try:
            if not match or not any(match.groups()):
                raise ValueError()
            if match[1]:
                start = int(match[1]); end = min(int(match[2]), end) if match[2] else end
            else:
                count = int(match[2])
                if count <= 0:
                    raise ValueError()
                start = max(0, size - count)
            if not 0 <= start <= end < size:
                raise ValueError()
            status = 206
        except ValueError:
            handler.send_response(416)
            handler.send_header('Content-Range', f'bytes */{size}')
            handler.send_header('Content-Length', '0')
            handler.end_headers()
            return
    handler.send_response(status)
    for key, value in [('Content-Type', mime), ('Content-Length', str(end - start + 1)),
                       ('Accept-Ranges', 'bytes'), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff')]:
        handler.send_header(key, value)
    for key, value in (extra_headers or {}).items():
        handler.send_header(key, value)
    if status == 206:
        handler.send_header('Content-Range', f'bytes {start}-{end}/{size}')
    handler.end_headers()
    try:
        with path.open('rb') as stream:
            stream.seek(start)
            left = end - start + 1
            while left:
                chunk = stream.read(min(left, 1024 * 1024))
                if not chunk:
                    break
                handler.wfile.write(chunk)
                left -= len(chunk)
    except (BrokenPipeError, ConnectionResetError):
        pass
