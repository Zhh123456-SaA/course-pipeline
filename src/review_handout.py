"""Publish a matched LaTeX/PDF edition per course at the daily Shanghai cutoff."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import zipfile

from course_review import LOCAL, collect, crop_bytes, digest
from ledger import atomic_write_json, dumps, load_json
from review_textext import tex_text
from selfstudy import contained

EDITION = 3
_THREAD_LOCK = threading.Lock()
_DAILY_HOUR = 22


def cutoff(now):
    local = now.astimezone(LOCAL) if now.tzinfo else now.replace(tzinfo=LOCAL)
    evening = local.replace(hour=_DAILY_HOUR, minute=0, second=0, microsecond=0)
    return evening if local >= evening else evening - timedelta(days=1)


def folder(lib, subject, course):
    root = contained(Path(lib), subject)
    return contained(root, '复习讲义', course)


def published(lib, subject, course):
    base = folder(lib,subject,course)
    current = load_json(str(base/'current.json'), {}) or {}
    revision = current.get('edition','')
    if re.fullmatch('[0-9a-f]{24}',revision):
        path = base/'版本'/revision
        if all((path/name).is_file() for name in ('handout.pdf','handout.tex','source.zip')):
            return path
    return None


_PREAMBLE = r"""\documentclass[UTF8,fontset=fandol,11pt,a4paper]{ctexart}
\usepackage[margin=22mm,top=22mm,bottom=22mm,headheight=15pt]{geometry}
\usepackage{graphicx,amsmath,amssymb,xcolor,fancyhdr,needspace}
\definecolor{ink}{HTML}{202D36}
\definecolor{tone}{HTML}{20564A}
\definecolor{muted}{HTML}{52645F}
\definecolor{line}{HTML}{C9D5D0}
\pagestyle{fancy}\fancyhf{}\renewcommand{\headrulewidth}{.3pt}
\graphicspath{{images/}}
\fancyhead[L]{\small\color{muted}学习库\hspace{.65em}/\hspace{.65em}错题与复习}
\fancyfoot[R]{\small\color{muted}\thepage}
\setlength{\parindent}{0pt}\setlength{\parskip}{4pt}
\setlength{\emergencystretch}{4em}\raggedright\raggedbottom
\newcommand{\rubric}[1]{{\small\sffamily\bfseries\color{tone}#1}\par}
\newcommand{\heading}[1]{{\Huge\bfseries\color{ink}#1}\par\vspace{3mm}}
\newcommand{\workline}{\vspace{4.5mm}\noindent{\color{line}\rule{\linewidth}{.35pt}}\par}
\newcommand{\gaprule}{\vspace{3mm}{\color{line}\rule{\linewidth}{.45pt}}\par\vspace{2mm}}
"""


def render_tex(course,cards,images,*,plain=False):
    def esc(text):
        return tex_text(text,plain=plain)
    topics = defaultdict(list)
    for n,c in enumerate(cards,1):
        topics[c['topic']].append((n,c))
    sections = {topic:i for i,topic in enumerate(topics,1)}
    out = [_PREAMBLE, r'\fancyhead[R]{\small\color{muted}'+esc(course)+'}',
           r'\begin{document}\color{ink}',r'\rubric{'+esc(course)+'}',r'\heading{复习自测}',
           f'{len(cards)} 组自测题，{len(topics)} 个知识点。先按原图和原问作答，再到后半册核对。',r'\gaprule']
    for n,c in enumerate(cards,1):
        pg = f" · 第 {c['page']} 页" if c['page'] else ''
        src = (c['stem'] or c['origin'] or '自主练习')+pg
        words = [t['q'] for t in c['turns'] if t.get('question',True)]
        together = sum(map(len,words))+len(c['prompt']) < 470
        out.append(r'\par\noindent\begin{minipage}{\linewidth}' if together else r'\Needspace{12\baselineskip}')
        out.extend([r'\rubric{自测 '+str(n)+'}',
                    r'{\small\color{muted}'+esc(src)+r'\hfill 解析见专题 '+str(sections[c['topic']])+'}',r'\par'])
        if c['id'] in images:
            out.append(r'\includegraphics[width=.82\linewidth,height=.225\textheight,keepaspectratio]{'+images[c['id']]+r'}\par\smallskip')
        out.append(r'\rubric{你的原问}')
        for text in words:
            out.append(esc(text)+r'\par')
        out.extend([r'\rubric{请你作答}',esc(c['prompt'])+r'\par',r'\workline\workline\smallskip'])
        if together:
            out.append(r'\end{minipage}\par\medskip')
    out.extend([r'\clearpage',r'\rubric{'+esc(course)+'}',r'\heading{知识点串讲}'])
    for topic,items in topics.items():
        idx = sections[topic]
        out.extend([r'\Needspace{9\baselineskip}',r'\gaprule',r'\rubric{专题 '+str(idx)+'}',
                    r'{\Large\bfseries '+esc(topic)+r'}\par',
                    r'{\small\color{muted}对应自测 '+ '、'.join(str(n) for n,_ in items)+'}'+r'\par'])
        principles = list(dict.fromkeys(p for _,c in items for p in c['principles']))
        if principles:
            out.append(esc('\n'.join(principles[:4]))+r'\par')
        for n,c in items:
            out.extend([r'\Needspace{4\baselineskip}',r'\rubric{回看第 '+str(n)+' 题}',esc(c['explanation'])+r'\par'])
    return '\n'.join(out+[r'\end{document}',''])


def compile_pdf(directory):
    binary = shutil.which('xelatex')
    if not binary:
        raise RuntimeError('未找到 XeLaTeX，请安装含中文字体的 TeX Live 后重新打开学习库。')
    env = dict(os.environ, SOURCE_DATE_EPOCH='946684800', FORCE_SOURCE_DATE='1',
               TZ='UTC', openin_any='p', openout_any='p')
    proc = subprocess.run([binary,'-no-shell-escape','-interaction=nonstopmode','-halt-on-error','handout.tex'],
                          cwd=directory,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          timeout=150,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode or not (directory/'handout.pdf').is_file():
        log = (directory/'handout.log')
        lines = log.read_text(encoding='utf8',errors='replace').splitlines() if log.exists() else []
        detail = next((s for s in lines if s.startswith('!')), 'XeLaTeX 未输出 PDF')
        raise RuntimeError('讲义排版失败。'+detail[:200])


def _zip(directory,names):
    with zipfile.ZipFile(directory/'source.zip','w') as archive:
        for name in sorted(names):
            info = zipfile.ZipInfo(name,date_time=(2000,1,1,0,0,0))
            info.create_system, info.external_attr = 3, 0o644 << 16
            archive.writestr(info,(directory/name).read_bytes(),compress_type=zipfile.ZIP_DEFLATED)


def publish(lib, key, cards, compiler):
    base = folder(lib,*key)
    versions = base/'版本'
    versions.mkdir(exist_ok=True,parents=True)
    # Include original-image contents, even if the source path is unchanged.
    pictures, names, hashes = {}, {}, {}
    for c in cards:
        payload = crop_bytes(c)
        if payload:
            h = sha256(payload).hexdigest()
            name = 'images/'+h+'.png'
            names[c['id']] = name
            pictures[name] = payload
            hashes[c['id']] = h
    tex = render_tex(key[1],cards,names)
    revision = digest([EDITION,tex,hashes])[:24]
    previous = published(lib,*key)
    target = versions/revision
    if previous == target:
        return False
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix='build-',dir=base) as scratch:
            work = Path(scratch)
            for name,data in pictures.items():
                path = work/name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
            texfile = work/'handout.tex'
            texfile.write_bytes(tex.encode('utf8'))
            try:
                compiler(work)
            except RuntimeError as exc:
                # An old formula may be malformed. Preserve it verbatim if XeLaTeX rejected it.
                plain = render_tex(key[1],cards,names,plain=True)
                if compiler is not compile_pdf or plain == tex or not str(exc).startswith('讲义排版失败'):
                    raise
                texfile.write_bytes(plain.encode('utf8'))
                compiler(work)
            _zip(work,['handout.tex',*pictures])
            ready = work/'edition'
            ready.mkdir()
            for name in ('handout.tex','handout.pdf','source.zip'):
                (work/name).replace(ready/name)
            ready.replace(target)
    atomic_write_json(str(base/'current.json'),{'edition':revision})
    return True


@contextmanager
def _writer(lib):
    """The process-level lock releases when the process exits, including a crash."""
    with _THREAD_LOCK:
        directory = Path(lib)/'.review-work'
        directory.mkdir(exist_ok=True)
        with (directory/'daily.lock').open('a+b') as lock:
            if not lock.tell():
                lock.write(b'0')
                lock.flush()
            lock.seek(0)
            if os.name == 'nt':
                import msvcrt
                try:
                    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:
                    yield None
                    return
            else:
                import fcntl
                try:
                    fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    yield None
                    return
            yield directory


def refresh(lib, now=None, *, compiler=None):
    day = cutoff(now or datetime.now(LOCAL))
    with _writer(lib) as work:
        if not work:
            return []
        state_path = work/'daily.json'
        state = load_json(str(state_path),{}) or {}
        # On restart also repair a missing current deliverable.
        if state.get('through') == day.isoformat() and state.get('version') == EDITION and all(
              published(lib,*key) for key in state.get('courses',[])):
            return []
        courses = collect(lib, through=day)
        changed, errors = [], {}
        for key,cards in courses.items():
            try:
                if publish(lib,key,cards,compiler or compile_pdf):
                    changed.append(key)
            except (OSError,RuntimeError,subprocess.SubprocessError,ValueError) as exc:
                errors[digest(key)] = str(exc)
        new = {'attempted':day.isoformat(),'version':EDITION,'courses':list(courses),'errors':errors}
        if not errors:
            new['through'] = day.isoformat()
        atomic_write_json(str(state_path),new)
        if errors:
            raise RuntimeError('；'.join(errors.values()))
        return changed


def start_daily(lib):
    stop = threading.Event()
    def run():
        while not stop.is_set():
            try:
                refresh(lib)
                now = datetime.now(LOCAL)
                # A short monotonic wait also observes a new wall-clock date after Windows wakes.
                delay = min(60,(cutoff(now)+timedelta(days=1)-now).total_seconds())
            except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
                print(f'复习讲义：{exc}',flush=True)
                delay = 1800
            stop.wait(max(1,delay))
    threading.Thread(target=run,name='daily-course-handouts',daemon=True).start()
    return stop
