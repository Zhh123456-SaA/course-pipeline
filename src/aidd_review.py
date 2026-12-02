import aidd_data
import aidd_lab


def save(lib, p):
    aidd_lab.unit_key(lib, p)
    run_id = p.get("id")
    group = p.get("group")
    previous = p.get("previous")
    text = p.get("text")

    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("无效的审计记录编号。")
    if type(group) is not int:
        raise ValueError("无效的分组行号。")
    if not isinstance(previous, str):
        raise ValueError("缺少上次显示的处理理由。")
    if not isinstance(text, str):
        raise ValueError("请输入处理理由。")
    text = text.strip()
    if not 1 <= len(text) <= 1600:
        raise ValueError("处理理由须为 1 至 1600 个字符。")

    with aidd_data.LOCK:
        book = aidd_data.state(lib)
        rec = book["runs"].get(run_id)
        if not isinstance(rec, dict) or "input" not in rec:
            raise ValueError("找不到该审计记录。")

        report = rec.get("report")
        groups = report.get("groups") if isinstance(report, dict) else None
        if not isinstance(groups, list):
            raise ValueError("该记录没有可用的审计分组。")
        for entry in groups:
            if not isinstance(entry, dict) or not {"identity", "rows", "disagree"} <= entry.keys():
                continue
            rows = entry["rows"]
            if isinstance(rows, list) and rows and type(rows[0]) is int and rows[0] == group:
                break
        else:
            raise ValueError("该行号不是本次审计的分组首行。")

        key = str(group)
        current = rec.get("reviews", {}).get(key, "")
        if text == current:
            return {"ok": True, "text": current}
        if previous != current:
            raise ValueError("处理理由已更新。请保留草稿，重新打开审计后核对已保存的内容。")

        rec.setdefault("reviews", {})[key] = text
        aidd_data.commit(lib, book)
        return {"ok": True, "text": text}
