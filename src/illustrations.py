# -*- coding: utf-8 -*-
"""当前回答的教学示意图与辅助标注；模型只提交几何规则，程序绘制 SVG。"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import math
from pathlib import Path
import re

import webimg

COLORS = {"blue": "#2563eb", "purple": "#7c3aed", "green": "#059669",
          "orange": "#ea580c", "pink": "#db2777", "gray": "#475569"}
SHAPES = {"ellipse", "rect", "polygon", "polyline", "arrow"}
VERSION = 1

PLAN_RULES = """只返回 JSON，不返回 SVG/HTML/代码：
{"ok":true,"title":"短标题","summary":"告诉学生先看哪里、如何对照这轮回答",
 "shapes":[{"shape":"ellipse","box":[0.1,0.1,0.8,0.7],"color":"blue"}],
 "annotations":[{"shape":"ellipse","box":[0.3,0.2,0.2,0.3],"label":"结构名称",
 "explanation":"与这轮回答配套的一句说明","quote":"从给定回答逐字摘出的依据",
 "confidence":0.95}]}
坐标是图像区域的 0~1 比例，不是像素；box=[左,上,宽,高]，不得超出图片。
可用 ellipse/rect 或 polygon/polyline/arrow；后三者使用 points:[[x,y],...]，arrow 仅两个点。
最多 24 个绘制形状、6 条编号注解；color 仅 blue/purple/green/orange/pink/gray。
注解 quote 必须逐字来自给定回答，label 和 explanation 必须说同一件事。不要编实验结果、比例尺、测量值。
不确定的结构不要标，不能完成就 ok=false。标题和说明用中文。"""


def answer_of(course_dir, lesson, page, tid, question, answer_key=""):
    """从真源取当前轮回答，避免把同页其他框、其他轮讲解送去配图。"""
    import study
    for row in reversed(study.ladder_of(course_dir, lesson)):
        if (int(row.get("p") or 0) == int(page or 0)
                and (row.get("tid") or "") == (tid or "")
                and (row.get("q") or "").strip() == (question or "").strip()
                and (not answer_key or hashlib.sha1(str(row.get("a") or "").encode("utf-8")).hexdigest() == answer_key)):
            return str(row.get("a") or "")
    return ""


def _text(value, limit=200):
    return str(value or "").strip()[:limit]


def _numbers(value, count=None):
    if not isinstance(value, (list, tuple)) or (count is not None and len(value) != count):
        return None
    if any(isinstance(n, bool) or not isinstance(n, (int, float))
           or not math.isfinite(n) or not 0 <= n <= 1 for n in value):
        return None
    return [round(float(n), 5) for n in value]


def _shape(obj):
    if not isinstance(obj, dict) or obj.get("shape") not in SHAPES:
        return None
    kind = obj["shape"]
    out = {"shape": kind, "color": obj.get("color") if obj.get("color") in COLORS else "blue"}
    if kind in ("rect", "ellipse"):
        box = _numbers(obj.get("box"), 4)
        if not box or box[2] <= .002 or box[3] <= .002 or box[0] + box[2] > 1.00001 or box[1] + box[3] > 1.00001:
            return None
        out["box"] = box
    else:
        pts = obj.get("points")
        if not isinstance(pts, list) or not 2 <= len(pts) <= 24:
            return None
        points = [_numbers(p, 2) for p in pts]
        if not all(points) or (kind == "polygon" and len(points) < 3) or (kind == "arrow" and len(points) != 2):
            return None
        out["points"] = points
    return out


def normalize_plan(obj, answer, kind):
    if not isinstance(obj, dict) or obj.get("ok") is not True:
        return {"title": "", "summary": "", "shapes": [], "annotations": []}
    out = {"title": _text(obj.get("title"), 40), "summary": _text(obj.get("summary"), 200),
           "shapes": [], "annotations": []}
    for raw in (obj.get("shapes") or [])[:24]:
        shape = _shape(raw)
        if shape:
            out["shapes"].append(shape)
    source = re.sub(r"\s+", "", answer or "")
    for raw in (obj.get("annotations") or [])[:6]:
        shape = _shape(raw)
        if not shape:
            continue
        quote = _text(raw.get("quote"), 240)
        if len(quote) < 3 or re.sub(r"\s+", "", quote) not in source:
            continue
        confidence = raw.get("confidence")
        if kind == "annotated" and (isinstance(confidence, bool) or not isinstance(confidence, (float, int))
                                     or not math.isfinite(confidence) or not .82 <= confidence <= 1):
            continue
        label, explanation = _text(raw.get("label"), 28), _text(raw.get("explanation"), 180)
        if not label or not explanation:
            continue
        out["annotations"].append({**shape, "label": label, "explanation": explanation, "quote": quote})
    if out["annotations"]:
        out["summary"] = "按编号对照这轮讲解：" + "；".join(
            f"{i+1} {note['label']}" for i, note in enumerate(out["annotations"])) + "。"
    return out


def _context(question, answer):
    return f"问题：{_text(question, 300)}\n这轮已保存回答：\n{_text(answer, 6000)}"


def plan_diagram(question, answer, *, backend=None):
    import engine
    obj, _meta = engine.chat_json(
        "你是教学示意图规划助手。依据给定回答画一张服务于解释的简化示意图。"
        "可以用椭圆和轮廓画细胞、细胞器，用线和箭头画过程。不要只写一张文字海报。"
        "示意图不必按真实比例，不能冒充显微照片。\n" + PLAN_RULES,
        _context(question, answer), max_tokens=4000, cap=4000, backend=backend)
    return obj


def annotate_image(path, question, answer, *, backend=None):
    import engine
    backend = engine.backend_of({'channel': backend})
    if backend in engine.BACKENDS:
        # 订阅通道：把原页图直接附给模型，一次调用同时看图与给标注规则。
        obj, _meta = engine.chat_json(
            "为这轮讲解给附上的原图添加辅助标注。只有看得清并与回答直接相关的结构才标。"
            "坐标按整张输入原图归一化；可以给细胞器轮廓、边界、箭头和编号。"
            "不改画原图，不标看不清或原图不存在的结构。原图不适合这轮讲解则 ok=false。"
            "仅主题相同不算相关：必须能对照本轮问题和回答中的具体位置、方向、变量或因果步骤。"
            "物理图的边界条件与变量含义必须一致，图上不存在的力、速度或坐标不能补画。"
            "不要输出 shapes，它仅用于另画示意图。\n" + PLAN_RULES,
            _context(question, answer) + "\n只输出 JSON，不要解释。",
            max_tokens=3000, backend=backend, images=[str(path)])
        return obj
    vision = engine.vision_client()
    if not vision.enabled:
        return None
    got = vision.followup(path,
        "为这轮讲解给原图添加辅助标注。只有看得清并与回答直接相关的结构才标。"
        "坐标按整张输入原图归一化；可以给细胞器轮廓、边界、箭头和编号。"
        "不改画原图，不标看不清或原图不存在的结构。原图不适合这轮讲解则 ok=false。"
        "仅主题相同不算相关：必须能对照本轮问题和回答中的具体位置、方向、变量或因果步骤。"
        "物理图的边界条件与变量含义必须一致，图上不存在的力、速度或坐标不能补画。"
        "不要输出 shapes，它仅用于另画示意图。\n" + PLAN_RULES + "\n" + _context(question, answer))
    return engine.parse_json(got.get("explanation") or "")


def render_svg(plan, kind, original=b"", mime="image/png"):
    """所有 XML 由程序生成；文字转义，图像仅嵌入受检的本地栅格字节。"""
    e = lambda s: html.escape(str(s), quote=True)
    cw, ch = 896, 460
    if original:
        from PIL import Image
        with Image.open(io.BytesIO(original)) as im:
            scale = min(896 / im.width, 600 / im.height)
            cw, ch = round(im.width * scale), round(im.height * scale)
    left, top = (960 - cw) / 2, 94
    marks = plan.get("annotations") or []
    height = top + ch + 55 + len(marks) * 42
    identity = "AI 辅助标注 · 待核对" if kind == "annotated" else "AI 教学示意图 · 待核对 · 非真实比例"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" viewBox="0 0 960 {height}">',
           f'<title>{e(plan["title"])}</title><desc>{e(plan["summary"])}</desc>',
           '<rect width="100%" height="100%" fill="#f8fafc"/>',
           '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8 Z" fill="context-stroke"/></marker></defs>',
           '<g font-family="Microsoft YaHei,PingFang SC,Arial,sans-serif">',
           f'<text x="32" y="38" font-size="{29 if len(plan["title"]) <= 30 else 22}" font-weight="bold" fill="#0f172a">{e(plan["title"])}</text>',
           f'<text x="32" y="72" font-size="20" fill="#475569">{e(identity)}</text>']
    if original:
        data = base64.b64encode(original).decode("ascii")
        out.append(f'<image x="{left}" y="{top}" width="{cw}" height="{ch}" href="data:{e(mime)};base64,{data}"/>')

    def draw(shape, highlight=False, index=0):
        color = COLORS[shape["color"]] if not highlight else list(COLORS.values())[index % len(COLORS)]
        style = f'stroke="{color}" stroke-width="{4 if highlight else 3}" fill="{color}" fill-opacity="{.13 if highlight else .12}"'
        if "box" in shape:
            x, y, w, h = shape["box"]
            x, y, w, h = left + x * cw, top + y * ch, w * cw, h * ch
            if shape["shape"] == "ellipse":
                out.append(f'<ellipse cx="{x+w/2:.3f}" cy="{y+h/2:.3f}" rx="{w/2:.3f}" ry="{h/2:.3f}" {style}/>')
                x += w / 2  # 编号贴近椭圆顶部边界，不能落在包围盒的空白角上
            else:
                out.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx="10" {style}/>')
        else:
            pts = [(left + x * cw, top + y * ch) for x, y in shape["points"]]
            x, y = pts[0]
            points = " ".join(f"{px:.3f},{py:.3f}" for px, py in pts)
            tag = "polygon" if shape["shape"] == "polygon" else "polyline"
            extra = ' marker-end="url(#arrow)"' if shape["shape"] == "arrow" else ""
            fill = style if tag == "polygon" else f'stroke="{color}" stroke-width="4" fill="none"'
            out.append(f'<{tag} points="{points}" {fill}{extra}/>')
        return x, y, color

    if kind == "generated":
        for shape in plan.get("shapes") or []:
            draw(shape)
    for i, mark in enumerate(marks):
        x, y, color = draw(mark, True, i)
        x, y = max(22, min(938, x)), max(top + 16, y - 14)
        out.extend([f'<circle cx="{x:.3f}" cy="{y:.3f}" r="17" fill="{color}" stroke="white" stroke-width="2"/>',
                    f'<text x="{x:.3f}" y="{y+8:.3f}" text-anchor="middle" font-size="24" fill="white">{i+1}</text>',
                    f'<text x="32" y="{top+ch+40+i*42}" font-size="25" fill="{color}">{i+1} · {e(mark["label"])}</text>'])
    out.append('</g></svg>')
    return "\n".join(out).encode("utf-8")


def _original_bytes(course_dir, image):
    sha, ext = image.get("sha1") or "", image.get("ext") or ""
    if not re.fullmatch(r"[a-f0-9]{40}", sha) or ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        raise ValueError("原图不是可标注的本地栅格图像")
    path = Path(webimg.web_dir(course_dir)) / (sha + ext)
    raw = path.read_bytes()
    if len(raw) > webimg.MAX_BYTES or hashlib.sha1(raw).hexdigest() != sha:
        raise ValueError("原图内容校验失败")
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}[ext]
    return str(path), raw, mime


def _materialize(course_dir, recipe):
    raw, mime = b"", "image/png"
    if recipe["kind"] == "annotated":
        _path, raw, mime = _original_bytes(course_dir, recipe["original"])
    svg = render_svg(recipe["plan"], recipe["kind"], raw, mime)
    sha = hashlib.sha1(svg).hexdigest()
    path = Path(webimg.web_dir(course_dir)) / (sha + ".svg")
    if path.is_file() and path.read_bytes() != svg:
        path.unlink()  # 仅修复内容寻址的派生 SVG，不触碰原图
    webimg.store_image(course_dir, {"raw": svg, "sha1": sha, "ext": ".svg"})
    return sha


def rebuild_asset(course_dir, sha):
    """历史页请求丢失的派生图时，从账本规则恢复；不调用模型。"""
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        return False
    import subscription_images
    if subscription_images.rebuild(course_dir,sha):return True
    entries = webimg.load_ledger(course_dir).get("presentations") or {}
    for entry in entries.values():
        for recipe, image in zip(entry.get("recipes") or [], (entry.get("result") or {}).get("images") or []):
            if image.get("sha1") == sha:
                try:
                    return _materialize(course_dir, recipe) == sha
                except (OSError, ValueError, KeyError):
                    return False
    return False


def find_for_answer(course_dir, course, query, question, answer, *, force=False,
                    finder=None, planner=None, annotator=None, mode='auto', backend=None):
    """缓存绑定当前回答；search只核对一张，diagram只画图，auto兼容旧调用。"""
    finder = finder or webimg.find_images
    planner = planner or (lambda q, a: plan_diagram(q, a, backend=backend))
    annotator = annotator or (lambda path, q, a: annotate_image(path, q, a, backend=backend))
    answer = str(answer or "").strip()
    # 老调用没有当前回答时维持兼容；不能凭空宣称图文已匹配。
    if not answer:
        return finder(course_dir, course, query, concept=question, force=force)
    key = hashlib.sha1(json.dumps([VERSION, query, question, answer]+([] if mode=='auto' else [mode]), ensure_ascii=False).encode("utf-8")).hexdigest()
    ledger = webimg.load_ledger(course_dir)
    cached = (ledger.get("presentations") or {}).get(key)
    if cached and not force:
        try:
            for recipe, image in zip(cached["recipes"], cached["result"]["images"]):
                if _materialize(course_dir, recipe) != image["sha1"]:
                    raise ValueError("图示规则版本不匹配")
            return {**cached["result"], "cached": True}
        except (OSError, ValueError, KeyError):
            pass

    base = finder(course_dir, course, query, concept=question, force=force) if mode!='diagram' else {'images':[]}
    pictures, recipes, issues = [], [], []

    def keep(plan, kind, original=None):
        recipe = {"kind": kind, "plan": plan}
        if original:
            recipe["original"] = original
        sha = _materialize(course_dir, recipe)
        meta = dict(original or {})
        meta.update({"sha1": sha, "ext": ".svg", "kind": kind, "gate": None,
                     "caption": plan["title"], "guide": plan["summary"], "question": question,
                     "answer_key": hashlib.sha1(answer.encode("utf-8")).hexdigest(),
                     "notes": [{"label": m["label"], "explanation": m["explanation"], "quote": m["quote"]}
                               for m in plan["annotations"]], "at": webimg._now()})
        if original:
            meta.update(original_sha1=original["sha1"], original_ext=original["ext"])
        else:
            meta.update(url="", domain="", license="", author="AI 教学示意图")
        pictures.append(meta); recipes.append(recipe)

    for original in (base.get("images") or [])[:(1 if mode=='search' else 2)]:
        try:
            if re.search(r"\bnd\b|no.?deriv", original.get("license") or "", re.I):
                continue
            path, _raw, _mime = _original_bytes(course_dir, original)
            plan = normalize_plan(annotator(path, question, answer), answer, "annotated")
            if plan["annotations"]:
                keep(plan, "annotated", original)
        except Exception as exc:
            issues.append(type(exc).__name__)
    if not pictures and mode!='search':
        try:
            plan = normalize_plan(planner(question, answer), answer, "generated")
            if plan["shapes"] and plan["annotations"]:
                keep(plan, "generated")
            else:
                issues.append("示意图规则不足或注解与当前回答无法对应")
        except Exception as exc:
            issues.append(type(exc).__name__)
    if not pictures:
        result={**base,'ok':False,'images':[],'query':query,'search_links':webimg.manual_search_links(question or query),
            'msg':'没有找到能对应本轮疑问的辅助图；可继续看原课件，或主动选择画示意图。',
            "visual_error": "配图注解暂未生成" + ("：" + ", ".join(issues) if issues else "")}
        if mode=='auto':return {**base,'visual_error':result['visual_error']}
        ledger=webimg.load_ledger(course_dir)
        ledger.setdefault('presentations',{})[key]={'recipes':[],'result':result}
        webimg.save_ledger(course_dir,ledger)
        return result
    result = {**base, "ok": True, "cached": False, "images": pictures, "query": query,
              "msg": "", "search_links": webimg.manual_search_links(question or query)}
    # finder 可能刚写过检索缓存，必须现读后合并，不能覆盖它。
    ledger = webimg.load_ledger(course_dir)
    ledger.setdefault("presentations", {})[key] = {"recipes": recipes, "result": result}
    for image in pictures:
        ledger.setdefault("by_sha1", {})[image["sha1"]] = {"kind": image["kind"], "ext": ".svg", "at": image["at"]}
    webimg.save_ledger(course_dir, ledger)
    return result
