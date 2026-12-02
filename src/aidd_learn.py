"""Use native notes, conversation and review records for coursepack blocks."""
import base64
import io
import json
import math
import re
import tempfile
import threading
from pathlib import Path

import aidd_catalog as collection
import cards
import coursepack
import selfstudy
import study
import ui
from ledger import content_hash, load_json

ASK_LOCK = threading.Lock()


def location(lib, payload):
    title, uid = payload["course"], payload["unit"]
    page = int(payload.get("page", 1))
    unit, block = collection.unit_context(lib, title, uid, page)
    return str(selfstudy.course_dir(lib, title)), collection.lesson(title, uid), page, unit, block


def snapshot(lib, p):
    root, lesson, page, _, _ = location(lib, p)
    note = selfstudy.get_note(lib, dict(p, lesson=lesson, page=page))
    return dict(note, threads=study.threads_of(root, lesson, page=page))


def save_note(lib, p):
    _, lesson, page, _, _ = location(lib, p)
    return selfstudy.save_note(lib, dict(p, lesson=lesson, page=page))


def crop_image(value, folder):
    if not value:
        return ()
    from PIL import Image
    if not isinstance(value, str) or not value.startswith("data:image/png;base64,") or len(value)>1500000:
        raise ValueError("请重新框选课页里的图片")
    raw = base64.b64decode(value.split(",", 1)[1], validate=True)
    with Image.open(io.BytesIO(raw)) as im:
        if im.format != "PNG" or max(im.size)>1600:
            raise ValueError("选区图片过大")
        path = Path(folder) / "selection.png"
        im.convert("RGB").save(path)
    return (str(path),)


def ask(lib, p):
    import engine
    root, lesson, page, unit, block = location(lib, p)
    question = p.get("question")
    if not isinstance(question, str) or not question.strip() or len(question)>4000:
        raise ValueError("请输入 4,000 字以内的问题")
    req, tid = str(p.get("request", "")), str(p.get("thread", ""))
    if not all(re.fullmatch(r"[a-zA-Z0-9-]{8,80}", key) for key in (tid, req)):
        raise ValueError("对话编号无效")
    quote = str(p.get("quote", ""))[:2000]
    rect = p.get("rect")
    if rect is not None and (not isinstance(rect, list) or len(rect)!=4
            or not all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=1 for x in rect)):
        raise ValueError("图中位置无效")
    with ASK_LOCK:
        turns = [r for r in study.ladder_of(root, lesson) if r.get("p")==page and r.get("tid")==tid]
        old = next((r for r in turns if (r.get("context") or {}).get("request_id")==req), None)
        if old:
            if old["q"] != question.strip():
                raise ValueError("请求编号已用于另一问题")
        else:
            context = {"course":p["course"], "unit":unit["title"], "block":collection.block_text(block),
                       "selection":quote, "relative_region":rect,
                       "history":[[r["q"], r["a"]] for r in turns[-5:]], "question":question}
            with tempfile.TemporaryDirectory() as folder:
                picture = crop_image(p.get("image"), folder)
                answer, _ = engine.chat("你是中文 AIDD 课的助教。用这一段材料和提问者的选区解释，给出可核对的例子；附图是学习者框选的内容。",
                                        json.dumps(context, ensure_ascii=False), images=picture, max_tokens=2500)
            if not answer or not answer.strip():
                raise ValueError("未获得回答，请重试")
            # Use the same writer lock as the original page reader.
            import serve
            with serve._STUDY_WRITE_LOCK:
                study.append_ladder(root, lesson, page, question, answer, tid=tid, sel=quote,
                                    rect=rect, gave_answer=True, context={"request_id":req})
    return snapshot(lib, p)


def review_cards(root, title):
    if title not in collection.titles():
        return []
    pack = load_json(str(Path(root) / ".ledger" / "coursepack.json"), {})
    if not pack:
        return []
    import pack_evidence
    answers = load_json(str(Path(root) / ".ledger" / "coursepack_answers.json"), {})
    result = []
    for uid, questions in [("", pack["diagnostic"]["items"])] + [
            (u["id"], coursepack.questions(u)) for u in pack["units"]]:
        for q in questions:
            if not pack_evidence.latest(answers.get(q["id"])):
                continue
            front = ui.esc(q["stem"])
            opts = {o["key"]:o["text"] for o in q.get("options", [])}
            if opts:
                front += "<br>" + "<br>".join(ui.esc(k + ". " + v) for k,v in opts.items())
            key = q.get("reference_answer") or " / ".join(opts.get(v,v) for v in q.get("answer", []))
            result.append({"id":"aidd-" + content_hash([title, uid, q["id"]]), "deck":"课程::"+title,
                           "fields":{"Front":front, "Back":ui.esc(key)+"<br>"+ui.esc(q["explanation"])},
                           "tags":["course-pipeline","AIDD",uid or "诊断"],
                           "source":{"kind":"coursepack","lecture":collection.lesson(title, uid),"qid":q["id"]}})
    for u in pack["units"]:
        uid = u["id"]
        threads = study.threads_of(root, collection.lesson(title, uid))
        made, _ = cards.build_cards_from_threads(title, u["title"], title,
                                                 content_hash([title,uid]), threads)
        result.extend(made)
    return result


def export(lib, p):
    root, _, _, _, _ = location(lib, p)
    title = p["course"]
    if p["action"]=="notes":
        import render
        with selfstudy.LOCK:
            selfstudy.export_notes(lib, title)
            lines = []
            for unit in coursepack.load(lib, title)["units"]:
                for t in study.threads_of(root, collection.lesson(title, unit["id"])):
                    lines.extend(["## " + unit["title"] + " · 第 " + str(t["page"]) + " 段", ""])
                    for turn in t["turns"]:
                        lines.extend(["> " + turn["q"], "", turn["a"], ""])
            if lines:
                render.write_note(str(Path(root)/"notes"/"_AIDD答疑.md"), title + " · 答疑", "\n".join(lines))
        return {"ok":True, "msg":"已将保存的笔记和答疑同步到课程 notes 文件夹"}
    import mistakes
    if p["action"] not in ("cards","anki"):
        raise ValueError("导出方式无效")
    with coursepack.LOCK:
        made = review_cards(root, title)
        reviewed, _ = cards.build_cards_from_mistakes(title, mistakes.list_of(root))
        saved, _ = cards.merge_cards(root, made + reviewed)
        if not saved.get("by_id"):
            raise ValueError("先完成一道练习或保存一次答疑，再导出复习卡")
        if saved != cards.load_cards(root):
            cards.save_cards(root, saved)
        rows = list(saved["by_id"].values())
        if p["action"]=="anki":
            report = cards.sync_to_anki(root, rows)
            return {"ok":True, "msg":"\n".join(report)}
        out = Path(root) / "cards" / "anki_import.tsv"
        cards.export_tsv(rows, str(out), notetype=cards.remembered_notetype(saved) or "Basic", deck="课程::"+title)
        return {"ok":True, "msg":f"已导出 {len(rows)} 张卡", "tsv":out.read_text(encoding="utf-8")}
