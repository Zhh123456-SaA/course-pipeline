# -*- coding: utf-8 -*-
"""课程流水线入口（S1：讲义 PDF → 账本 → 笔记）。

用法：
    python run.py --course <课程名> ingest     # source\\ + 外部素材文件夹 → 账本 + 页图
    python run.py --course <课程名> render     # 账本 → notes\\*.md
    python run.py --course <课程名> all        # 两步都做
    python run.py --course <课程名> check      # 体检：账本/图片/笔记 一致性

设计要点：
  - `source\\` 只读；账本 `.ledger\\` 是唯一真相源；`notes\\`、`assets\\` 可删可重建
  - 源 PDF 指纹没变就跳过重算（缓存）；页图缺了就补渲染
  - **外部素材文件夹**（本机配置 `<库>\\.sources.json`）：课件不复制进库，
    直接读你自己那份文件夹（只读），文件夹里每份课件记一个「教材名」→
    页面分四层：课程 → 教材 → 课件 → 小节。见 src/extsources.py
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
sys.path.insert(0, os.path.join(HERE, "src"))

try:  # 控制台是 GBK，中文会炸 —— 这里兜个底，保证不崩
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from ledger import Ledger, atomic_write_text, sha256_file  # noqa: E402
import archive  # noqa: E402
import backfill as backfill_mod  # noqa: E402
import cards as cards_mod  # noqa: E402
import engine  # noqa: E402
import extsources  # noqa: E402
import kcs as kcs_mod  # noqa: E402
import lesson_html  # noqa: E402
import libroot  # noqa: E402
import mistakes as mistakes_mod  # noqa: E402
import pdf_source  # noqa: E402
import serve as serve_mod  # noqa: E402
import study  # noqa: E402
import source_ingest  # noqa: E402
import qa  # noqa: E402
import render  # noqa: E402
import targets as targets_mod  # noqa: E402
import topic as topic_mod  # noqa: E402
import webimg  # noqa: E402
import selfstudy  # noqa: E402

def library_root() -> str:
    """学习库（讲义 + Obsidian 笔记 + Anki 账本）的根目录。

    解析优先级见 `src/libroot.py`：环境变量 `COURSE_LIB` → 程序目录下的
    `library.path` → 兜底 `../学习库`。

    ★ 两条来由：
    ① 自测必须能跑在**一次性沙箱库**里，绝不允许把真实课程当测试床
       （真实事故：s1_idempotent 直接对着用户真实课程跑，还 rmtree 它的 notes/）；
    ② 库的位置是用户的决定。写死相对路径的结果是把讲义和 Obsidian 笔记
       塞在**插件开发工作区内部** —— 位置本身就摆错了。
    """
    return libroot.resolve(HERE)


def course_root(course: str) -> str:
    return os.path.join(library_root(), course)


def ledger_of(course: str) -> Ledger:
    return Ledger(os.path.join(course_root(course), ".ledger"))


def images_ok(assets_dir: str, page_count: int) -> bool:
    if not os.path.isdir(assets_dir):
        return False
    # ★ 后缀不能写死 `.png`：PDF 出 `.png`，Office 出 `.jpg`。
    #   原来只数 `.png` → 有 PPTX 的课永远满足不了这条 → **每次 ingest 都要
    #   重新转一遍 Office、重抽一遍文字**（cmd_check 早就按两种后缀数了，
    #   这里漏了；加外部素材文件夹时才暴露出来：那几份 PPT 每跑一次都要重转）。
    have = len([f for f in os.listdir(assets_dir)
                if re.fullmatch(r"p\d+\.(png|jpe?g|webp)", f, re.I)])
    return have >= page_count


# ---------------------------------------------------------------- ingest

def cmd_ingest(course: str, force: bool = False, images: bool = True,
               scale: float = 1.6) -> list[str]:
    """把素材摄进账本：`source\\` 一层 + 本机配置里的**外部素材文件夹**。

    ★ 外部文件夹（判据 ../../.ai-memory/external-sources-req.md）
    ------------------------------------------------------------
    用户要的是「打开生物课，就能打开『细胞生物学导论』文件夹里的所有课程」，
    但**课件不复制进库** —— 那些原件在他自己那儿（`D:\\绩点大战\\细胞生物学导论`）。
    于是：

      * 文件夹清单读本机配置 `<库>\\.sources.json`（见 src/extsources.py）；
      * 那个文件夹**只读**：读它的字节，页图与转换产物一律落回库里；
      * 文件夹里每份课件记一个**教材名**（`group`），页面靠它分四层
        （课程 → 教材 → 课件 → 小节）；
      * 同一份课件两处都有时 **`source\\` 优先**，并且如实报告，不静默丢一份（D6）。
    """
    root = course_root(course)
    src_dir = os.path.join(root, "source")
    if not os.path.isdir(src_dir) and not os.path.isdir(os.path.join(root, '.imports')):
        raise SystemExit(f"找不到素材目录：{src_dir}\n请把讲义 PDF 放进这个文件夹。")

    led = ledger_of(course)
    sources = led.load_sources()
    report: list[str] = []

    ext, warns = extsources.scan(library_root(), course)
    report += warns
    # 一份课件两处都有时怎么算（D6，2026-10-12 实测后修订）：
    #   * **内容**用 `source\` 那份（手动放进库是更明确的意图）；
    #   * **教材名照记** —— 实测发现第一版把教材名一起丢掉，于是第 3 章
    #     掉在教材外面，用户看到的不是「细胞生物学导论 → 第 3/4/5 章」，
    #     而是「第 3 章 + 一个只装第 4/5 章的教材」。教材归属问的是
    #     "这份课件属于哪本教材"，跟"字节从哪读"是两件事。
    ext_group: dict[str, str] = {}
    for one in ext:
        ext_group.setdefault(one["stem"], one["group"])

    # 计划表 [(文件路径, 教材名)]。`source\` 先来 → 同名时内容以它为准。
    # 库内课件若在某个外部文件夹里也有同名，教材名照样认领。
    plan: list[tuple[str, str]] = [
        (f, ext_group.get(os.path.splitext(os.path.basename(f))[0], ""))
        for f in sorted(glob.glob(os.path.join(src_dir, "*")))
        if os.path.isfile(f) and source_ingest.supported(f)
    ]
    taken = {os.path.splitext(os.path.basename(f))[0] for f, _g in plan}

    for one in ext:
        if one["stem"] in taken:
            g = ext_group.get(one["stem"]) or ""
            report.append(f"[dup ] {one['stem']}：source\\ 里也有这份课件，"
                          f"**内容用 source\\ 那份**，跳过 {one['path']}"
                          + (f"（教材名仍记「{g}」）" if g else ""))
            continue
        taken.add(one["stem"])
        plan.append((one["path"], one["group"]))

    for path, group in selfstudy.imported_sources(root, sources):
        stem = os.path.splitext(os.path.basename(path))[0]
        if stem not in taken:
            taken.add(stem)
            plan.append((path, group))

    if not plan:
        raise SystemExit(f"{src_dir} 里没有可摄取的素材"
                         f"（支持 {'、'.join(source_ingest.ALL_SUFFIXES)}）"
                         f"，本机配置的外部素材文件夹里也没有。")

    for path, group in plan:
        stem = os.path.splitext(os.path.basename(path))[0]
        slug = sources['sources'].get(stem, {}).get('slug') or pdf_source.slugify(stem)
        digest = sha256_file(path)
        rec = sources["sources"].get(stem)
        assets_dir = os.path.join(root, "assets", slug)

        # ★ 教材名变了也要重记（改了配置、或这份课件从外部挪进了 source\\）——
        #   否则"源没变"会把旧归属一直留着，页面就分错了层。
        same_group = ((rec or {}).get("group") or "") == group
        unchanged = (rec is not None and rec.get("sha256") == digest
                     and led.load_pages(stem) is not None)
        need_imgs = images and not images_ok(assets_dir, rec.get("page_count", 0) if rec else 0)

        if unchanged and same_group and not force and not need_imgs:
            report.append(f"[skip] {stem}  源未变化（{rec['page_count']} 页）"
                          + (f"　📚 {group}" if group else ""))
            continue

        data = source_ingest.ingest_any(path, images_dir=assets_dir, scale=scale,
                                        render_images=images)
        data["id"] = stem
        data["slug"] = slug
        data["file"] = os.path.basename(path)
        data["sha256"] = digest
        led.save_pages(stem, data)

        # 整条**重建**（不是就地改）：教材名没了就该真的没掉，不能留旧值。
        # 空教材名**不写这个键** —— 物理/线代那些老账本一个字节都不用动。
        entry = {
            "file": os.path.basename(path),
            "slug": slug,
            "sha256": digest,
            "page_count": data["page_count"],
            "boilerplate": data["boilerplate"],
            "running_head": data["running_head"],
        }
        if group:
            entry["group"] = group
        if (rec or {}).get('imported') and os.path.commonpath([
                os.path.abspath(path), os.path.join(root, '.imports')]) == os.path.join(root, '.imports'):
            entry['imported'] = True
        sources["sources"][stem] = entry
        kind = data.get("kind", "pdf")
        warn = data.get("warn") or ""
        report.append(f"[ingest] {stem}  {data['page_count']} 页"
                      f"（{kind}），剥掉页眉行 "
                      f"{sum(p['lines_removed'] for p in data['pages'])} 处"
                      + (f"　📚 {group}" if group else "")
                      + (f"　⚠️ {warn}" if warn else ""))

    led.save_sources(sources)
    return report


# ---------------------------------------------------------------- render

def cmd_render(course: str, images: bool = True) -> list[str]:
    root = course_root(course)
    led = ledger_of(course)
    sources = led.load_sources()
    if not sources["sources"]:
        raise SystemExit("账本是空的，先跑 ingest。")

    notes_dir = os.path.join(root, "notes")
    os.makedirs(notes_dir, exist_ok=True)
    report: list[str] = []
    index_items: list[dict] = []

    arch = archive.load_archive(root)
    kcs_data = kcs_mod.load_kcs(root)
    kcs_by_lecture = {c.get("id"): (c.get("kcs") or [])
                      for c in kcs_data.get("chapters", [])}
    outline_by_lecture = {c.get("id"): (c.get("outline") or {})
                          for c in kcs_data.get("chapters", [])}

    # 你在这套页面上和 AI 的对话（子对话）—— 按讲次分好，逐页挂进笔记。
    # 用户原话：「我希望制作成子对话的形式……可以之后再调出来读」；
    # 评审结论：对话在这之前**没有任何出口**（Obsidian 里一个字都没有）。
    th_by_stem: dict[str, list[dict]] = {}
    for lesson in study.lessons_of(root):
        stem = study.stem_of(lesson)
        if stem not in sources["sources"]:
            continue
        got = study.threads_of(root, lesson)
        if got:
            th_by_stem.setdefault(stem, []).extend(got)
    n_threads = sum(len(v) for v in th_by_stem.values())

    # ❌ 错题（判据 mistakes-req.md Q8：用户裁决「两边都要」）——
    # 讲次笔记里**按页挂**（复习到那一页就得看见它），另外出一页总表。
    mk_by_stem: dict[str, list[dict]] = {}
    for r in mistakes_mod.list_of(root):
        stem = study.stem_of(r.get("lesson") or "")
        if stem:
            mk_by_stem.setdefault(stem, []).append(r)
    n_mk = sum(len(v) for v in mk_by_stem.values())

    for stem in sorted(sources["sources"]):
        data = led.load_pages(stem)
        if data is None:
            report.append(f"[warn] {stem} 账本缺 pages 记录，跳过")
            continue

        # 归档进来的框选追问，按页号分组后交给渲染器
        ann_by_page: dict[int, list[dict]] = {}
        for a in archive.annotations_for_lecture(arch, stem):
            ann_by_page.setdefault(int(a.get("page", 0)), []).append(a)

        lec_kcs = kcs_by_lecture.get(stem) or []
        th_page = render.render_threads_by_page(th_by_stem.get(stem, []))
        mk_page = render.group_by_page(mk_by_stem.get(stem, []))
        # 🖼 自动搜来的配图（按讲次取：图挂在"过课件"那节课上，笔记按讲次生成；
        #    第一个参数是**课程目录** —— 与 study.* 一致）
        img_page = webimg.images_by_page_for_stem(root, stem)
        body = render.render_lecture_body(course, data, include_images=images,
                                          annotations_by_page=ann_by_page,
                                          kcs=lec_kcs,
                                          outline=outline_by_lecture.get(stem),
                                          threads_by_page=th_page,
                                          images_by_page=img_page,
                                          mistakes_by_page=mk_page)
        note_name = f"{stem}.md"
        title = stem
        if data.get("running_head"):
            title = f"{stem} · {data['running_head']}"
        render.write_note(os.path.join(notes_dir, note_name), title, body)
        index_items.append({
            "title": title,
            "note_name": note_name,
            "page_count": data["page_count"],
            "running_head": data.get("running_head", ""),
        })
        ann_note = f"，含归档追问 {sum(len(v) for v in ann_by_page.values())} 条" if ann_by_page else ""
        kc_note = f"，{len(lec_kcs)} 个知识点" if lec_kcs else ""
        th_note = f"，含我和 AI 的对话 {sum(len(v) for v in th_page.values())} 段" if th_page else ""
        mk_note = f"，含错题 {sum(len(v) for v in mk_page.values())} 条" if mk_page else ""
        report.append(f"[note] {note_name}  {data['page_count']} 页"
                      f"{ann_note}{kc_note}{th_note}{mk_note}")

    render.write_note(
        os.path.join(notes_dir, "_课程索引.md"),
        f"{course} · 课程索引",
        render.render_index_body(course, index_items),
    )
    report.append(f"[note] _课程索引.md  {len(index_items)} 讲")

    # 「我和 AI 的对话」总表：给对话一个**能反复翻的**出口
    # （讲次笔记里也按页挂了一份；这一页是全集 + 双链回各页，方便从图谱翻回来）
    if n_threads:
        stem_note = {stem: stem for stem in sources["sources"]}   # 双链不带 .md
        render.write_note(
            os.path.join(notes_dir, "_我和AI的对话.md"),
            f"{course} · 我和 AI 的对话",
            render.render_threads_page(course, th_by_stem, stem_note),
            tail=render.TH_HANDWRITTEN,
        )
        n_turn = sum(len(t.get("turns") or []) for v in th_by_stem.values() for t in v)
        report.append(f"[note] _我和AI的对话.md  {n_threads} 段对话 / {n_turn} 轮")

    # 「❌ 我的错题」总表（Q8）：按讲次 → 页分组，带双链跳回原页
    if n_mk:
        stem_note = {stem: stem for stem in sources["sources"]}
        render.write_note(
            os.path.join(notes_dir, "_我的错题.md"),
            f"{course} · 我的错题",
            render.render_mistakes_page(course, mk_by_stem, stem_note),
            tail=render.MK_HANDWRITTEN,
        )
        n_due = sum(1 for v in mk_by_stem.values() for r in v if r.get("due"))
        report.append(f"[note] _我的错题.md  {n_mk} 条错题"
                      + (f"（{n_due} 条到期）" if n_due else ""))

    # 知识点总览（只在真有骨架时才写）
    chapters = [c for c in kcs_data.get("chapters", []) if c.get("kcs")]
    if chapters:
        render.write_note(
            os.path.join(notes_dir, "_知识点总览.md"),
            f"{course} · 知识点总览",
            render.render_overview_body(course, chapters),
        )
        total = sum(len(c.get("kcs") or []) for c in chapters)
        report.append(f"[note] _知识点总览.md  {total} 个知识点")

        # 自测问题清单：陈述句读完会觉得懂了，问句才会暴露没懂
        n_q = sum(len(k.get("self_test") or []) for c in chapters for k in (c.get("kcs") or []))
        if n_q:
            render.write_note(
                os.path.join(notes_dir, "_问题清单.md"),
                f"{course} · 自测问题",
                render.render_questions_page(course, chapters),
            )
            report.append(f"[note] _问题清单.md  {n_q} 道自测题")

        # ---- 知识点原子笔记（Obsidian 图谱靠它们长出来）----
        kc_dir = os.path.join(notes_dir, "知识点")
        os.makedirs(kc_dir, exist_ok=True)
        wanted: set[str] = set()
        n_notes = 0
        for c in chapters:
            lec_label = (c.get("outline") or {}).get("title") or c.get("label") or c["id"]
            kcs = c.get("kcs") or []
            by_id = {k["id"]: k for k in kcs}
            # 反向链接：谁依赖我
            back: dict[str, list[dict]] = {}
            for k in kcs:
                for d in k.get("deps") or []:
                    back.setdefault(d, []).append(k)
            for k in kcs:
                name = render.kc_note_name(k) + ".md"
                wanted.add(name)
                body = render.render_kc_note(k, lec_label, c["id"],
                                             c.get("outline") or {},
                                             by_id, back.get(k["id"], []))
                # 知识点笔记是原子笔记：正文由程序全量生成，手写区在文件末尾
                render.write_kc_note(os.path.join(kc_dir, name), k.get("label", ""), body)
                n_notes += 1
        # 清掉本次没生成的（知识点被合并/改名留下的孤儿）—— 这个目录由程序独占，删是安全的
        orphans = [f for f in os.listdir(kc_dir)
                   if f.endswith(".md") and f not in wanted]
        for f in orphans:
            os.remove(os.path.join(kc_dir, f))
        report.append(f"[note] 知识点/*.md  {n_notes} 篇原子笔记"
                      + (f"，清掉 {len(orphans)} 个孤儿" if orphans else ""))

    # 使用指南（不参与自动生成，只在你没改过时写入）
    guide_path = os.path.join(notes_dir, "_怎么用这个库.md")
    if not os.path.exists(guide_path):
        atomic_write_text(guide_path, render.render_guide())
        report.append("[note] _怎么用这个库.md  已生成使用指南")
    selfstudy.export_notes(library_root(), course)
    return report


# ---------------------------------------------------------------- archive

def cmd_archive(course: str, ann_roots: list[str] | None = None) -> list[str]:
    """把 ppt-deepreader 的框选追问归档进学习库账本。

    数据源默认为用户实际在用的那份（D:\\1\\ppt-deepreader\\.pdw_work）；
    代码依赖仍只指向真源（见 R14 / 冲突 C-4 的裁决）。
    """
    root = course_root(course)
    led = ledger_of(course)
    sources = led.load_sources()
    roots = ann_roots or archive.DEFAULT_ANN_ROOTS

    data, report = archive.build_archive(root, roots)
    if not data.get("scanned"):
        # 一组批注源都没扫到：可能是源目录被清空/挪走，此时**不能动账本**，
        # 否则会把你辛苦攒的批注一锅端掉。
        report.append(f"[warn] 在 {roots} 下没找到任何批注（annotations.json），"
                      f"账本保持原样（不删不改）")
        return report

    slug_by_lecture = {stem: (rec.get("slug") or pdf_source.slugify(stem))
                       for stem, rec in sources["sources"].items()}
    n_crop = archive.copy_crops(data, root, slug_by_lecture)
    archive.save_archive(root, data)

    matched = sum(1 for r in data["by_sha1"].values() if r.get("lecture_id"))
    report.append(f"[done ] 扫到 {data['scanned']} 组批注；"
                  f"{len(data['by_sha1'])} 组属于本课程已入账"
                  f"（其中 {matched} 组匹配到讲次）；复制裁剪图 {n_crop} 张")
    return report


# ---------------------------------------------------------------- cards

def cmd_cards(course: str, sync: bool = False, rebuild: bool = False,
              ai: bool = True, prune: bool = False) -> list[str]:
    """把归档的追问变成 Anki 卡片。

    - **有提问**的批注 → 直接制卡（题面 = 你自己问过的问题）
    - **没提问**的批注 → 用 AI 从**解答**反推一道题（复用真源 deepreader 的引擎）
    - 卡片身份稳定（源自 sha1+页号+序号），所以重跑不会重复制卡；
    - `anki_note_id` 存在账本里，已推过的不会再推；
    - 不加 --sync 时只生成 + 导出 TSV，不碰 Anki。
    """
    root = course_root(course)
    led = ledger_of(course)
    sources = led.load_sources()
    arch = archive.load_archive(root)

    report: list[str] = []

    # 无提问的批注：用 AI 从解答反推题目（引擎来自真源 ppt-deepreader，兑现 R13）
    provider = None
    if ai:
        ok, why = qa.engine_available()
        if ok:
            def provider(ann, _root=root):  # type: ignore[misc]
                return qa.generate_question(_root, ann.get("explanation", ""),
                                            ann.get("latex", ""))
            report.append("[ai   ] 无提问的批注将用 AI 从解答反推题目"
                          "（引擎复用真源 ppt-deepreader，结果有缓存）")
        else:
            report.append(f"[warn] AI 出题不可用：{why} —— 无提问的批注会被跳过")

    import aidd_learn
    all_cards = aidd_learn.review_cards(root, course)
    all_skipped: list[dict] = []
    for sha, rec in sorted(arch.get("by_sha1", {}).items()):
        lec = rec.get("lecture_id")
        if not lec:
            continue
        slug = (sources["sources"].get(lec, {}).get("slug")
                or pdf_source.slugify(lec))
        crop_dir = os.path.join(root, "assets", slug, "ann")
        anns = []
        for a in rec["annotations"]:
            b = dict(a)
            b["_sha1"] = sha
            anns.append(b)
        made, skipped = cards_mod.build_cards(course, lec, rec.get("source_file", ""),
                                              anns, slug, crop_dir,
                                              question_provider=provider)
        all_cards += made
        all_skipped += skipped

    # ---- 「我和 AI 的对话」也出卡（用户要的「一键出卡」）----
    # 闸门在 cards.thread_turn_cardable：只有 **AI 真的讲了** 的那一轮才出卡。
    # 阶梯追问里大多数轮次 AI 只是在反问你 —— 把反问当答案做成卡就是垃圾卡。
    n_th_cards = 0
    n_th_seen = 0
    n_turn_seen = 0
    th_skip_reasons: list[str] = []
    for lesson in study.lessons_of(root):
        stem = study.stem_of(lesson)
        src = sources["sources"].get(stem)
        if not src:
            continue
        threads = study.threads_of(root, lesson)
        if not threads:
            continue
        # ★ 自动搜来的配图：按 (对话编号, 页) 分组喂给出卡器（判据 web-images-req.md）。
        #   path 用绝对路径 —— Anki 的 store_media 要的是文件路径。
        by_tid: dict = {}
        for it in webimg.images_for_page(root, lesson):
            key = (str(it.get("tid") or ""), int(it.get("p") or 0))
            by_tid.setdefault(key, []).append({
                "path": os.path.join(webimg.web_dir(root), str(it.get("file") or "")),
                "domain": it.get("domain") or "", "url": it.get("url") or "",
                "caption": it.get("caption") or "",
                # ★ 许可与作者也要带上（卡背要标许可，不只是标出处）
                "license": it.get("license") or "", "author": it.get("author") or "",
                "kind": it.get("kind") or "", "guide": it.get("guide") or "", "notes": it.get("notes") or []})
        made, skipped = cards_mod.build_cards_from_threads(
            course, lesson, src.get("file", ""), src.get("sha256", ""), threads,
            question_provider=provider, images_by_tid=by_tid)
        all_cards += made
        all_skipped += skipped
        n_th_cards += len(made)
        n_th_seen += len(threads)
        n_turn_seen += sum(len(t.get("turns") or []) for t in threads)
        th_skip_reasons += [s["reason"] for s in skipped]
    if n_th_cards:
        report.append(f"[card ] 从「我和 AI 的对话」出了 {n_th_cards} 张"
                      f"（只收 AI 真的给了讲解的那几轮）")
    if n_th_seen:
        # 别让"出了几张"变成黑箱：把两种跳过原因分开报（它们要采取的动作完全不同）。
        no_expl = sum(1 for r in th_skip_reasons if "没有给出讲解" in r)
        need_ai = sum(1 for r in th_skip_reasons if "反推" in r)
        front_fix = sum(1 for r in th_skip_reasons if "表态" in r)
        bits = [f"对话 {n_th_seen} 段 / {n_turn_seen} 轮 → 出 {n_th_cards} 张"]
        if no_expl:
            bits.append(f"{no_expl} 轮 AI 只是在反问你（跳过，那种卡背面是空的）")
        if front_fix:
            bits.append(f"{front_fix} 轮你这句是表态、题面得靠 AI 反推")
        if need_ai:
            bits.append(f"{need_ai} 轮题面没反推出来（跳过）")
        report.append("[card ] " + "；".join(bits))
        if no_expl and not n_th_cards:
            report.append("[tip  ] 想让某一段变成卡：在那段对话里说一句「别问了直接讲」，"
                          "那一轮 AI 会给你完整讲解 —— 下次跑 cards 它就成卡了。")
        for r in th_skip_reasons[:3]:
            report.append(f"[skip ] {r}")

    # ---- ❌ 错题也出卡（Q8 的第三个来源）----
    # 一条错题一张卡：正面 = 题面（+ 出处），背面 = **错步 + 错因 + 订正**。
    # 「我上次错在哪」比「正确答案」更值钱 —— 这是用户选 A+B 档的初衷。
    # sim=true 的卡进单独的「模拟」牌组（Q2 硬规矩①：模拟不许混进真实队列）。
    mk_rows = mistakes_mod.list_of(root)
    if mk_rows:
        mk_cards, mk_skipped = cards_mod.build_cards_from_mistakes(course, mk_rows)
        all_cards += mk_cards
        all_skipped += mk_skipped
        report.append(f"[card ] 从错题本出了 {len(mk_cards)} 张"
                      f"（账本里 {len(mk_rows)} 条）")
        for s in mk_skipped[:3]:
            report.append(f"[skip ] {s['reason']}")

    if not all_cards:
        msg = ["[warn] 没有可制卡的追问 —— 先跑 archive（需账本里有匹配到讲次的批注）"]
        for s in all_skipped:
            msg.append(f"[skip ] {s['lecture']} 第 {s['page']} 页：{s['reason']}")
        return msg

    # ★ 这里**不能**写成 `data, report = ...` —— 那样会把上面攒的 report 整条丢掉。
    #   实测踩到：出卡这里的 `[card ]/[tip ]` 提示、以及"AI 出题不可用"的警告
    #   全都不见了（用户看到的是一句都没有，出 0 张卡却不知道为什么）。
    data, rep_merge = cards_mod.merge_cards(root, all_cards)
    report += rep_merge
    cards_mod.save_cards(root, data)

    # 剔除「按当前规则不该存在」的卡 —— **必须显式 --prune**。
    # 为什么不再自动：踩过两次 ——
    #   ① 保存顺序写错，把剔除结果又写回去了；
    #   ② 加 --no-ai 跑一次就会把 AI 卡全删掉（这次压根没构建它们）。
    # 自动删除用户数据太危险，改成显式开关。
    removed: list[dict] = []
    if prune:
        removed = cards_mod.prune_cards(root, {c["id"] for c in all_cards})
        if removed:
            report.append(f"[prune] 剔除 {len(removed)} 张不合规的卡："
                          + "、".join(f"{r['source'].get('page')}页#{r['id'].split(':')[-1]}"
                                      for r in removed))
        else:
            report.append("[prune] 没有需要剔除的卡")
    else:
        _valid = {c["id"] for c in all_cards}
        stale = [c for c in cards_mod.load_cards(root).get("by_id", {}).values()
                 if c["id"] not in _valid]
        if stale:
            report.append(f"[tip  ] 账本里有 {len(stale)} 张本次未构建的卡"
                          f"（例如 {stale[0]['id']}）。确认要删就加 --prune")

    if all_skipped:
        report.append(f"[skip ] 跳过 {len(all_skipped)} 条无提问的批注（不制卡，但仍在账本里）："
                      + "、".join(f"{s['page']}页" for s in all_skipped[:6]))

    # 探测目标 Anki 的笔记类型：中文版没有 Basic 这个名字（叫「问答题」），
    # 表头写错会导致导入失败或建出错误的类型。
    # 探测顺序：① 问 AnkiConnect（最准）→ ② 账本里记住的上次同步用的类型
    # → ③ 退回 Basic 并**明确告警**。
    #
    # ★ 为什么要第 ② 步：Anki 不开的时候（离线导 TSV 是常见用法）原来一律退回
    #   Basic，中文版用户拿去导入就踩坑 —— 明明上次同步成功用的就是「问答题」，
    #   这个事实不该丢。
    notetype = cards_mod.remembered_notetype(data)
    src = "账本记住的" if notetype else ""
    ac = cards_mod.AnkiConnect()
    if ac.available():
        picked, _fmap = ac.pick_basic_model()
        if picked:
            notetype, src = picked, "从 Anki 探测到的"
    if notetype:
        report.append(f"[anki ] 笔记类型：**{notetype}**（{src}）")
    else:
        notetype = "Basic"
        report.append("[warn] 探不到 Anki、账本里也没记过笔记类型，"
                      "先按 Basic 导出 —— **中文版 Anki 请手改成「问答题」**，"
                      "或开一次 Anki 再跑本命令。")

    out_dir = os.path.join(root, "cards")
    os.makedirs(out_dir, exist_ok=True)
    tsv = os.path.join(out_dir, "anki_import.tsv")
    cards_mod.export_tsv(sorted(data["by_id"].values(), key=lambda c: c["id"]),
                         tsv, notetype=notetype, deck=f"课程::{course}")
    report.append(f"[export] 已导出到 {os.path.relpath(tsv, root)}"
                  f"（笔记类型 {notetype}，可直接用 Anki 导入）")

    if sync:
        if rebuild:
            try:
                n = cards_mod.reset_deck(root, f"课程::{course}")
                report.append(f"[anki ] 已清空牌组并重置账本（删除 {n} 张卡），准备重建")
            except cards_mod.AnkiError as e:
                report.append(f"[warn] 重建失败：{e}")
        report += cards_mod.sync_to_anki(root, all_cards)
        # 被剔除的卡如果之前已经推给 Anki，这里一并删掉，别让它留在你的复习队列里
        stale_ids = [r["anki_note_id"] for r in removed if r.get("anki_note_id")]
        if stale_ids:
            ac2 = cards_mod.AnkiConnect()
            if ac2.available():
                try:
                    ac2.delete_notes(stale_ids)
                    report.append(f"[anki ] 已从 Anki 删除 {len(stale_ids)} 张不合规的卡")
                except cards_mod.AnkiError as e:
                    report.append(f"[warn] 删除旧卡失败：{e}")
    else:
        report.append("[tip  ] 想直接推进 Anki：加 --sync（需 Anki 已打开）")
    return report


# ---------------------------------------------------------------- kcs

def cmd_kcs(course: str, window: int = 8, ai: bool = True) -> list[str]:
    """从讲义页 + 你的追问里提炼知识点骨架（S2）。

    - 按「页窗口」分批喂给模型（默认 8 页一批）；
    - 每批**带上你在这个区间的追问**，并明确要求优先把它们提炼成知识点；
    - 结果按窗口内容哈希缓存，没变就不重算（也不花钱）；
    - 把追问按页号挂到对应知识点上（知识点 ← 你真正问过的问题）。
    """
    root = course_root(course)
    led = ledger_of(course)
    sources = led.load_sources()
    if not sources["sources"]:
        raise SystemExit("账本是空的，先跑 ingest。")
    arch = archive.load_archive(root)

    if not ai:
        return ["[warn] --no-ai：知识点提取需要模型，已跳过"]
    ok, why = engine.available()
    if not ok:
        return [f"[warn] 引擎不可用：{why}"]

    data = kcs_mod.load_kcs(root)
    data["title"] = f"{course} · 知识骨架"
    report: list[str] = []

    # ★ 讲次前缀必须**互不重复**（id 同时是原子笔记的文件名，撞了就是互相覆盖）。
    #   实测事故：`第3章-细胞膜与表面…` 与 `第三章细胞膜习题合集…` 都算成 `C03`，
    #   13 个 id 撞车 → 程序拒绝写盘，那一章再也进不了骨架。
    #   账本里已有的前缀一律保留（改了就是断链），新来的避让成 C03b/C03c…
    kept = {str(c.get("id") or ""): kcs_mod.prefix_of_chapter(c)
            for c in (data.get("chapters") or [])}
    kept = {k: v for k, v in kept.items() if k and v}
    prefixes = kcs_mod.assign_prefixes(sorted(sources["sources"]), kept)
    for stem, p in prefixes.items():
        base = kcs_mod.lecture_prefix(stem)
        if p != base:
            report.append(f"[ns   ] {stem}：知识点前缀用 {p}"
                          f"（{base} 已被同一章的另一份课件占用，避让以免 id 撞车）")

    for stem in sorted(sources["sources"]):
        pages_data = led.load_pages(stem)
        if not pages_data:
            report.append(f"[warn] {stem} 账本缺 pages 记录，跳过")
            continue
        anns = archive.annotations_for_lecture(arch, stem)
        label = pages_data.get("running_head") or stem
        found, outline, rep = kcs_mod.extract_lecture(root, stem, label,
                                                      pages_data["pages"], anns,
                                                      window=window,
                                                      prefix=prefixes.get(stem, ""))
        report += rep
        n = kcs_mod.link_questions(found, anns)
        if n:
            report.append(f"[link ] {stem}：{n} 条追问挂到了知识点上")

        # 把知识点抽象成「自测问题」—— 陈述句读完会觉得懂了，问句才会暴露没懂
        if found and outline:
            key = qa.kc_qa_key(outline, found, engine.model_name())
            qcache = qa.load_kc_qa_cache(root)
            if key in qcache.get("by_key", {}):
                qmap = qcache["by_key"][key]["questions"]
                report.append(f"[ask  ] {stem}：自测问题命中缓存")
            else:
                try:
                    qmap, qmeta = qa.generate_kc_questions(root, outline, found)
                    qcache.setdefault("by_key", {})[key] = {"questions": qmap, "meta": qmeta}
                    report.append(f"[ask  ] {stem}：{len(qmap)} 个知识点出了 "
                                  f"{sum(len(v) for v in qmap.values())} 道自测题"
                                  f"（{qmeta.get('tokens', 0)} token）")
                except Exception as e:  # noqa: BLE001
                    report.append(f"[warn ] {stem} 自测问题生成失败：{e}")
                    qmap = {}
                qa.save_kc_qa_cache(root, qcache)
            for k in found:
                qs = qmap.get(k["id"]) or []
                if qs:
                    k["self_test"] = qs

        order = [k["id"] for k in sorted(found, key=lambda x: (x.get("page") or 0, x["id"]))]
        kcs_mod.put_lecture(data, stem, label, found, outline=outline, order=order)

    # ★ 保存前查一次**跨讲次 id 重复**。id 同时是原子笔记的文件名，
    #   两讲撞 id = 后写的悄无声息覆盖先写的（实测：lecture01/02/03 老版都得到
    #   `lectur`）。宁可在这里报错拦住，也不要写出一份被覆盖过的笔记。
    dups = kcs_mod.duplicate_kc_ids(data.get("chapters") or [])
    if dups:
        sample = "；".join(f"{k}（{ '、'.join(v) }）" for k, v in list(dups.items())[:5])
        raise SystemExit(
            f"[error] 有 {len(dups)} 个知识点 id 跨讲次重复，原子笔记会互相覆盖，已拒绝写入。\n"
            f"        例如：{sample}\n"
            f"        原因通常是两讲的文件名前缀算成了同一个。请检查 kcs.lecture_prefix()，"
            f"或把讲义文件改名成带了讲次编号的形式（如 lecture01 xxx.pdf）。")

    kcs_mod.save_kcs(root, data)
    total = sum(len(c.get("kcs") or []) for c in data["chapters"])
    report.append(f"[done ] 骨架共 {total} 个知识点，"
                  f"已写入 .ledger/kcs.json（跑 render 会渲染进笔记）")
    return report


# ---------------------------------------------------------------- lesson（HTML 课）

def cmd_lesson(course: str, only: str | None = None,
               mode: str = lesson_html.MODE_ASK) -> list[str]:
    """把知识点渲染成**可交互的 HTML 课**（每节课 = 课件里的一个「部分」）。

    两种课型，对应**两条不同的管道**（用户确认的分科决定）：

    - `ask-first`（记忆型，如生物）：**先问 → 你答 → 看答案**。
      检索练习：Markdown 把答案摊开，你读完以为会了；这里先问你，你才知道不会。
    - `teach-first`（数理，如物理）：**先教 → 你记 → 考你 → 你手写答**。
      用户原话：「你教授我——我记笔记——你出题考我——**我用平板做答，有过程**」。
      数理没法"先回忆"一个还没学过的推导，所以顺序反过来；
      而且作答区是**贴手写**——数学物理的解答打字打不出来，过程本身才是要看见的东西。

    详见 src/lesson_html.py 顶部的说明。
    """
    root = course_root(course)
    led = ledger_of(course)
    sources = led.load_sources()
    data = kcs_mod.load_kcs(root)
    chapters = data.get("chapters") or []
    if not chapters:
        return ["[warn] 还没有知识点骨架，先跑 kcs"]

    slugs = {stem: (rec.get("slug") or pdf_source.slugify(stem))
             for stem, rec in sources["sources"].items()}
    report: list[str] = []
    n_lesson = n_kc = n_q = 0
    produced: set[str] = set()

    # 过课件时划的线 / 提的问题 —— 用来**支配**这一步的呈现
    # （"第一遍的产出支配后面"，见 lesson_html 里 build_lesson 的 mine_html）
    marks_by_page = study.marks_by_page(root)
    if marks_by_page:
        report.append(f"[marks] 账本里有 {sum(v['n'] for v in marks_by_page.values())} 处课件标记"
                      f"，涉及 {len(marks_by_page)} 页 —— 会标进对应的知识点")

    # ❌ 错题按节分好（判据 ../../.ai-memory/mistakes-req.md Q7）：本节那几条会挂在课页上，
    # 做错的题就在眼前这一页，不用回工作台翻。一条都没有的节，课页上不显示区块。
    mk_by_lesson = mistakes_mod.by_lesson(root)
    if mk_by_lesson:
        n_mk = sum(len(v) for v in mk_by_lesson.values())
        n_due = sum(1 for v in mk_by_lesson.values() for r in v if r.get("due"))
        report.append(f"[错题] 账本里有 {n_mk} 条错题"
                      + (f"（{n_due} 条到期）" if n_due else "")
                      + "，会挂到各自那一节的课页上")

    for ch in chapters:
        stem = ch.get("id")
        slug = slugs.get(stem)
        # ★ 页图的**真实文件名**必须先查出来，不能猜扩展名。
        #   实测事故：PDF 出 `.png`、Office 出 `.jpg`，而生成器写死了 `.jpg` ——
        #   于是**所有 PDF 课程的课全是破图**（物理 15 节 56 张、线代 5 节 16 张），
        #   而且不报错、不失败：用户打开只看到"课件第 N 页"下面空着。
        asset_dir = os.path.join(root, "assets", slug) if slug else ""
        page_file: dict[int, str] = {}
        if asset_dir and os.path.isdir(asset_dir):
            for fn in os.listdir(asset_dir):
                m = re.fullmatch(r"p(\d+)\.(png|jpe?g|webp)", fn, re.I)
                if m:
                    page_file[int(m.group(1))] = fn
        miss_img: list[int] = []

        # ---- 过课件：整讲**一页**，翻页看原件 + 拖框标记 + 框上提问 --------------
        # 不分「部分」也不出题 —— 这一步的目的只是让他产生两种信号
        # （「这里重要」的划线、与「这里不懂」的提问），不是学。
        if mode == lesson_html.MODE_SURVEY:
            # ★ 必须把**页文本**一起嵌进去：阶梯追问要拿它当依据。
            #   实测踩到：一开始只传 {no, src}，页文本全是空的 →
            #   追问 prompt 里的「课件第 N 页原文」是空白，AI 只能瞎问。
            _pd = led.load_pages(stem) or {}
            _text_of = {int(p["no"]): (p.get("text") or "")
                        for p in (_pd.get("pages") or [])}
            plist = [{"no": n, "src": f"../assets/{slug}/{fn}",
                      "text": _text_of.get(n, "")}
                     for n, fn in sorted(page_file.items())]
            if not plist:
                report.append(f"[skip ] {stem}：没有页图，过课件页生成不了")
                continue
            html_text = lesson_html.build_survey(course, ch, plist, html_name=stem)
            fn = lesson_html.safe_filename(f"{stem} - 过课件")
            p = lesson_html.write_lesson(root, fn, html_text)
            produced.add(os.path.normcase(os.path.abspath(p)))
            n_lesson += 1
            report.append(f"[survey] {os.path.relpath(p, root)}  {len(plist)} 页"
                          f"（拖框标记 / 框上提问，导出后 study --import 进账本）")
            continue

        parts = (ch.get("outline") or {}).get("parts") or []
        # 没有导览结构时，把全部知识点当成一节
        names = [p["label"] for p in parts] or ["全部"]

        for part in names:
            if only and part != only:
                continue
            ordered = lesson_html.kcs_of_part(ch, part)
            if not ordered:
                report.append(f"[skip ] {stem} · {part}：这个部分没有知识点")
                continue
            # 一个部分装不下就拆成多节 —— 绝不截断（截断会静默丢知识点）
            chunks = lesson_html.split_lessons(ordered)
            titles = lesson_html.lesson_names(part, len(chunks))

            for title, picked in zip(titles, chunks):
                def img_of(k, _slug=slug, _pf=page_file, _miss=miss_img):
                    pg = int(k.get("page") or 0)
                    fn = _pf.get(pg)
                    if not _slug or not fn:
                        if pg:
                            _miss.append(pg)
                        return None, pg
                    # HTML 在 <课程>/lessons/ 下，页图在 <课程>/assets/<slug>/
                    return f"../assets/{_slug}/{fn}", pg

                html_text = lesson_html.build_lesson(
                    course, ch, title, picked, img_of, mode=mode,
                    marks_by_page=marks_by_page,
                    mistakes_by_lesson=mk_by_lesson)
                # 文件名单里带上课型，两种形态可以并存互不覆盖
                fn = lesson_html.safe_filename(f"{stem} - {title}")
                p = lesson_html.write_lesson(root, fn, html_text)
                produced.add(os.path.normcase(os.path.abspath(p)))
                nq = sum(len(k.get("self_test") or []) for k in picked)
                n_lesson += 1
                n_kc += len(picked)
                n_q += nq
                report.append(f"[lesson] {os.path.relpath(p, root)}  "
                              f"{len(picked)} 个知识点 · {nq} 道题")

        # 找不到页图必须**大声报**，不能默默少一张图（这次就是默默全丢）
        if miss_img:
            uniq = sorted(set(miss_img))
            report.append(f"[warn ] {stem}：有 {len(uniq)} 个知识点找不到页图"
                          f"（第 {uniq[:8]}{'…' if len(uniq) > 8 else ''} 页），"
                          f"课里对应位置会没有课件原页。检查 assets/ 是否渲染全了。")

    # 清掉上次留下的孤儿课：分节规则一变（比如"一个部分装不下就拆成 1/2、2/2"），
    # 旧文件名就没人认领了。`lessons/` 是程序独占目录，可以清。
    #
    # ★ 只清**同一课型**的孤儿（见 lesson_html.clean_orphans 的说明：
    #   早先按"本次没产出的一律删"，跑一次 --mode survey 把 15 节 ask-first 全删了）。
    #   另外指定 `--part` 时也不清，否则会删掉你没让它生成的节。
    n_orphan = 0
    if not only and n_lesson:
        n_orphan = lesson_html.clean_orphans(os.path.join(root, "lessons"),
                                             produced, mode)
        if n_orphan:
            report.append(f"[clean] 删掉 {n_orphan} 个上一版留下的孤儿课（{mode}）")

    if not n_lesson:
        report.append("[warn] 没有生成任何一节（--part 名字对不上？）")
    else:
        # 标记页如果没有知识点挂上去，会**悄悄消失**（实测：表格页 15/56/69/99/117
        # 上没有知识点的 page，用户在那些页划的线就丢在账本里没人看）。
        # 宁可吵一句，也不要把他的信号吞掉。
        kc_pages = {int(k.get("page") or 0)
                    for ch in chapters for k in (ch.get("kcs") or [])}
        orphan_pages = sorted(set(marks_by_page) - kc_pages)
        if orphan_pages:
            n = sum(marks_by_page[p]["n"] for p in orphan_pages)
            report.append(f"[warn ] 有 {n} 处标记落在没有知识点的页上"
                          f"（第 {orphan_pages[:8]}{'…' if len(orphan_pages) > 8 else ''} 页），"
                          f"它们不会出现在任何一节里 —— 这些页多半没抽出知识点。")
        report.append(f"[done ] {n_lesson} 节课 · {n_kc} 个知识点 · {n_q} 道题；"
                      f"双击 lessons/ 下的 .html 即可打开（完全离线）")
    return report


def cmd_topic(course: str) -> list[str]:
    """生成/更新一个**专题**的单元骨架（没有课件的那种）。

    专题与课程的区别只有一条：**有 `source.json` 是课程，只有 `kcs.json` 是专题**。
    所以这一步就是把骨架写进 `.ledger/kcs.json`；单元页由服务端现渲染
    （`/_t/<专题>/<W3>`），不生成静态文件 —— 免得出现一份会和账本漂移的副本。

    **幂等**，且不碰 `study.json`（你的设计稿和对话都在那儿）。
    """
    lines = topic_mod.build(library_root(), course)
    n = len(topic_mod.units_of(library_root(), course))
    lines.append(f"[done ] 专题「{course}」{n} 个单元；"
                 f"打开工作台点进去即可（python run.py serve）")
    return lines


def cmd_target(course: str) -> list[str]:
    """扫靶子工程 + 把它的检查跑一遍（**只读**，且只跑白名单里的命令）。

    靶子 = 「你自己的项目」（专题里用来做设计题的那个）。这里做两件事：
      ① **现扫事实**：文件数/行数/依赖图/入口 HTML —— 单元页上的「现场证据」就是它；
      ② **跑检查**：零构建、可复现、跑它自己的测试……
         每条跑完比对目录指纹，证明工作台**没动过**你的项目。
    """
    ids: list[str] = []
    if course:
        for u in topic_mod.units_of(library_root(), course):
            for tid in u.get("targets") or []:
                if tid not in ids:
                    ids.append(tid)
    if not ids:
        ids = list(targets_mod.TARGETS)
    lines: list[str] = []
    for tid in ids:
        lines += targets_mod.summary(library_root(), tid)
    return lines


# ---------------------------------------------------------------- study（学习记录）

def cmd_study(course: str, import_path: str | None = None) -> list[str]:
    """把 HTML 课里的作答**收进账本**；不带 --import 时只汇报攒了多少。

    为什么必须有这一步：课里的三档自评、手写解答、框选提问原本**只活在浏览器的
    localStorage 里** —— 导出成 JSON 落到下载目录就没人管了。
    那与本项目「账本是唯一真相源」的铁律直接冲突，而且：
      · 用户砍掉「今日学习清单」的根因就是"没有掌握度数据"；
      · L2「AI 读你的推导」需要图先进账本才读得到。
    """
    root = course_root(course)
    if import_path:
        # study.* 要的是**课程根目录**（它自己拼 .ledger/study.json 与 study/shots/），
        # 不是 .ledger 目录本身 —— 别把 led.root 传进去
        lines = study.merge_file(root, import_path)
        return lines + study.summarize(root)
    return study.summarize(root)


# ---------------------------------------------------------------- refill（存量补讲）

def cmd_refill(course: str, dry_run: bool = False) -> list[str]:
    """把账本里「**整段都在反问、一次讲解都没给**」的老对话补一次讲解。

    为什么要有它：判据 `.ai-memory/tutor-answer-first-req.md`。老阶梯一律先反问、
    连续卡壳 3 次才给答案，而他一直在认真回答 —— 计数到不了 3，
    于是实测有一段 9 轮对话 `gave_answer` 全 false：既没答案也出不了卡。
    改 prompt 只救得了以后的对话，这些旧段得补讲（见 `src/backfill.py`）。

    `--course` 可以省略：不给就是**整个学习库**（每门课扫一遍）。
    带 `--dry-run` 只列出要补哪些段，不调模型、不写账本。
    """
    root = course_root(course) if course else library_root()
    if not os.path.isdir(root):
        return [f"[补讲] 目录不存在：{root}"]
    return backfill_mod.backfill(root, dry_run=dry_run)


# ---------------------------------------------------------------- mistakes（错题本）

def cmd_mistakes(course: str) -> list[str]:
    """错题本汇总：欠着几道、哪几道到期、各自到什么状态。

    判据 `../../.ai-memory/mistakes-req.md`。**这一层不调模型** ——
    「哪道题我不会」是他自己点的（三档自评），不是模型猜的。
    """
    root = course_root(course)
    lines = mistakes_mod.summary(root)
    if not os.path.isdir(root):
        lines.append(f"  （注意：课程目录不存在 {root}）")
    return lines


# ---------------------------------------------------------------- check

def cmd_check(course: str) -> list[str]:
    root = course_root(course)
    led = ledger_of(course)
    sources = led.load_sources()
    out: list[str] = []
    out.append(f"课程目录：{root}")
    out.append(f"账本讲数：{len(sources['sources'])}")
    for stem in sorted(sources["sources"]):
        rec = sources["sources"][stem]
        data = led.load_pages(stem)
        note = os.path.join(root, "notes", f"{stem}.md")
        slug = rec.get("slug", pdf_source.slugify(stem))
        imgs = os.path.join(root, "assets", slug)
        # 只数「页图」pNNN.xxx，且后缀不能写死 —— PDF 出 .png，Office 出 .jpg。
        # 只认 .png 的话，PPTX 课程永远报 images=MISS(0/132)（实测踩过）。
        n_img = (len([f for f in os.listdir(imgs)
                      if re.fullmatch(r"p\d+\.(png|jpe?g)", f, re.I)])
                 if os.path.isdir(imgs) else 0)
        ok_pages = "OK " if data else "MISS"
        ok_note = "OK " if os.path.exists(note) else "MISS"
        ok_img = "OK " if n_img >= rec["page_count"] else "MISS"
        out.append(f"  {stem:16s} pages={ok_pages} note={ok_note} "
                   f"images={ok_img}({n_img}/{rec['page_count']})"
                   + (f"  📚 {rec['group']}" if rec.get("group") else ""))
    # 外部素材文件夹（课件不复制进库 —— 见 src/extsources.py）。
    # 文件夹改名/挪位置之后，"课还在但摄取不到新东西"，所以必须能一眼看出来。
    for f in extsources.status(library_root(), course):
        out.append(f"  外部素材文件夹：{f['name']} —— "
                   + (f"在，{f['n_files']} 份课件" if f["exists"] else "**不在**（改过名/挪过位置？）")
                   + f"\n      {f['dir']}")
    # 学习记录（自评 / 追问 / 手写解答）也纳入体检 —— 它现在是最有价值的数据，
    # 而"存在浏览器里"的东西最容易悄悄没有
    for line in study.summarize(root):
        out.append("  " + line)
    # 错题本也纳入体检（Q7 的计数就长在这上面：欠着几道、哪几道到期）
    for line in mistakes_mod.summary(root):
        out.append("  " + line)
    return out


# ---------------------------------------------------------------- clean

def cmd_clean(course: str) -> list[str]:
    """删掉 assets/ 与 notes/。

    这两个目录按铁律 1 是「可删可重建」的：内容全部来自账本。
    图片目录名规则变过（空格 → 连字符）时会留下孤儿目录，用这个清掉。
    **绝不碰 source/ 与 .ledger/**。
    """
    import shutil
    root = course_root(course)
    out: list[str] = []
    for sub in ("assets", "notes"):
        p = os.path.join(root, sub)
        if os.path.isdir(p):
            n = sum(len(f) for _d, _s, f in os.walk(p))
            shutil.rmtree(p)
            out.append(f"[clean] 删除 {sub}/（{n} 个文件），重跑可无损重建")
        else:
            out.append(f"[clean] {sub}/ 不存在，跳过")
    return out


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="课程流水线：讲义 PDF → 账本 → 笔记")
    ap.add_argument("--course", default="",
                    help="课程名（对应 <学习库>\\<课程名>）；serve 时可省略")
    ap.add_argument("--port", type=int, default=8021, help="serve 动作：端口")
    ap.add_argument("--host", default="127.0.0.1",
                    help="serve 动作：绑哪个地址。默认 127.0.0.1（只有本机能连）；"
                         "要让平板/手机连，用 0.0.0.0")
    ap.add_argument("--open-browser", action="store_true",
                    help="serve 动作：起来后自动打开浏览器")
    ap.add_argument("--no-images", action="store_true", help="不渲染页图")
    ap.add_argument("--scale", type=float, default=1.6, help="页图缩放（默认 1.6）")
    ap.add_argument("--force", action="store_true", help="忽略缓存，强制重算")
    ap.add_argument("--report", default=None, help="把报告写到这个 UTF-8 文件")
    ap.add_argument("--ann-root", action="append", default=None,
                    help="批注数据源目录（可多次；默认扫 D:\\1\\ppt-deepreader\\.pdw_work）")
    ap.add_argument("--window", type=int, default=8,
                    help="kcs 动作：每批喂给模型多少页（默认 8）")
    ap.add_argument("--prune", action="store_true",
                    help="cards 动作：删掉本次未构建的卡（默认不删，避免误删）")
    ap.add_argument("--no-ai", action="store_true",
                    help="cards 动作：不用 AI 给无提问的批注出题")
    ap.add_argument("--rebuild", action="store_true",
                    help="cards 动作：先清空牌组并重置账本，再全部重建（规则变更后用）")
    ap.add_argument("--sync", action="store_true",
                    help="cards 动作：把卡片推进 Anki（需 Anki 已打开）")
    ap.add_argument("--import", dest="import_path", default=None,
                    help="study 动作：导入 HTML 课「导出我的作答」生成的 "
                         "study-*.json（给文件或目录都行）")
    ap.add_argument("--mode", default="ask-first",
                    choices=["survey", "ask-first", "teach-first"],
                    help="lesson 动作：survey=过课件（翻页看原件 + 拖框标记 + 框上提问）；"
                         "ask-first=先问后看（记忆型，如生物）；"
                         "teach-first=先教后考 + 手写作答（数理，如物理）")
    ap.add_argument("--part", default=None,
                    help="lesson 动作：只生成这一节（课件里的「部分」名）；"
                         "缺省则每个部分各生成一节")
    ap.add_argument("--dry-run", action="store_true",
                    help="refill 动作：只列出「整段都在反问」的旧对话要补哪些段，"
                         "不调模型、不写账本")
    ap.add_argument("action",
                    choices=["ingest", "render", "archive", "cards", "kcs",
                             "lesson", "study", "topic", "target", "refill",
                             "mistakes", "serve", "all", "check", "clean"])
    args = ap.parse_args(argv)

    # serve 与 refill 不需要指定课程（refill 不给 --course 就是整个学习库）；其余动作都要
    if args.action not in ("serve", "refill") and not args.course:
        ap.error("--course 是必填的（serve / refill 除外）")

    if args.course:
        import catalog
        try:
            args.course = catalog.storage_subject(library_root(), args.course)
        except (ValueError, OSError) as exc:
            ap.error(str(exc))

    if args.action == "serve":
        serve_mod.serve(library_root(), course=args.course, port=args.port,
                        host=args.host, open_browser=args.open_browser)
        return 0

    lines: list[str] = []
    if args.action == "clean":
        lines += cmd_clean(args.course)
    if args.action in ("ingest", "all"):
        lines += cmd_ingest(args.course, force=args.force,
                            images=not args.no_images, scale=args.scale)
    if args.action in ("archive", "all"):
        lines += cmd_archive(args.course, args.ann_root)
    if args.action == "kcs":
        lines += cmd_kcs(args.course, window=args.window, ai=not args.no_ai)
    if args.action == "lesson":
        lines += cmd_lesson(args.course, only=args.part, mode=args.mode)
    if args.action == "study":
        lines += cmd_study(args.course, import_path=args.import_path)
    if args.action == "mistakes":
        lines += cmd_mistakes(args.course)
    if args.action == "refill":
        lines += cmd_refill(args.course, dry_run=args.dry_run)
    if args.action == "topic":
        lines += cmd_topic(args.course)
    if args.action == "target":
        lines += cmd_target(args.course)
    if args.action in ("cards",):
        lines += cmd_cards(args.course, sync=args.sync, rebuild=args.rebuild,
                           ai=not args.no_ai, prune=args.prune)
    if args.action in ("render", "all"):
        lines += cmd_render(args.course, images=not args.no_images)
    if args.action == "check":
        lines += cmd_check(args.course)

    text = "\n".join(lines) + "\n"
    if args.report:
        atomic_write_text(args.report, text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
