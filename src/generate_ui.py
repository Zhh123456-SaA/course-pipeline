# -*- coding: utf-8 -*-
"""「AI 生成新课程」页面（与「导入课件答疑」明确分开）。

判据 ../../.ai-memory/frontend-bookshelf-req.md §5：
  * 有现成讲义 → 走 `/_import`（本机提取，不调模型）；
  * 没有讲义 → 这里让聪明模型生成单元骨架；
  * **没配置模型时页面照样打开**，写清缺什么、配置档在哪，不假装能生成。
"""
from __future__ import annotations

import json

import generate
import ui


def _status_card(status: dict) -> str:
    ok = bool(status.get("ok"))
    title = "接口已就绪" if ok else "接口已就绪，但还缺配置"
    cls = "card" if ok else "card"
    bits = []
    if status.get("model"):
        bits.append("模型：<code>%s</code>" % ui.esc(status["model"]))
    if status.get("base_url"):
        bits.append("网关：<code>%s</code>" % ui.esc(status["base_url"]))
    if status.get("api_key_env"):
        bits.append("密钥环境变量：<code>%s</code>" % ui.esc(status["api_key_env"]))
    bits.append("配置档：<code>%s</code>" % ui.esc(status.get("config_path") or ""))
    detail = ""
    if not ok:
        detail = ('<p class="lead">%s</p>'
                  '<p class="hint">生成功能不会在未配置时调用任何模型；'
                  '配好之后刷新本页即可使用。</p>' % ui.esc(status.get("why") or ""))
    return ('<section class="%s"><span class="kicker">生成接口</span>'
            '<h3>%s</h3>%s<p class="hint">%s</p>'
            '<details><summary>配置示例（写入上方的 .generator.json）</summary>'
            '<pre class="sample">%s</pre></details></section>'
            % (cls, ui.esc(title), detail, " · ".join(bits),
               ui.esc(json.dumps(generate.sample_config(), ensure_ascii=False, indent=2))))


_FORM_JS = r"""
(() => {
  const form = document.getElementById('gen-form');
  const button = document.getElementById('gen-run');
  const box = document.getElementById('gen-result');
  if (!form) return;
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const data = {
      subject: document.getElementById('gen-subject').value.trim(),
      course: document.getElementById('gen-course').value.trim(),
      goal: document.getElementById('gen-goal').value.trim(),
      units: Number(document.getElementById('gen-units').value) || 6,
    };
    if (!data.subject || !data.course || !data.goal) return;
    button.disabled = true;
    box.textContent = '正在生成图文教学、示例与练习，可能需要几分钟…';
    try {
      const res = await fetch('/api/generate-course', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data),
      });
      const j = await res.json();
      if (!j.ok) throw Error(j.msg || '生成未完成');
      box.textContent = '已生成：' + j.course + ' · ' + j.units + ' 个单元 / '
        + j.kcs + ' 个知识点';
      const a = document.createElement('a');
      a.className = 'btn'; a.href = j.url; a.textContent = '打开新课程 →';
      box.appendChild(document.createElement('br'));
      box.appendChild(a);
    } catch (err) {
      box.textContent = '未完成：' + err.message;
    } finally {
      button.disabled = false;
    }
  });
})();
"""


def render_page(library_root: str, subjects: list[str]) -> str:
    status = generate.status(library_root)
    ok = bool(status.get("ok"))
    options = "".join('<option value="%s"></option>' % ui.esc(s) for s in subjects)
    body = [
        '<div class="pagehead"><span class="kicker">没有讲义？从图文教学开始</span>',
        '<h1>AI 生成新课程</h1>',
        '<p class="lead">给学科、课程名和学习目标，让聪明的模型生成一份'
        '「情境 → 主旨与示意图 → 短解释 → 示例 → 练习」的递进课程。'
        '生成结果写进账本，之后和专题一样学。</p>',
        '<p class="hint">这和「导入课件」是两件事：导入是**你已经有一份讲义**，'
        '程序只在本机提取文字和页图；生成是**没有讲义**，需要模型写内容。'
        '<a href="/_import">有现成课件？去导入 · 边看边问 →</a></p>',
        '</div>',
        _status_card(status),
        '<form id="gen-form" class="card" style="max-width:820px;margin-top:18px">',
        '<div class="field"><label for="gen-subject">学科</label>'
        '<input id="gen-subject" list="gen-subjects" required maxlength="60" '
        'placeholder="例如：物理"><datalist id="gen-subjects">%s</datalist>'
        '<small>书架会按这个学科名分组；已有学科可直接填。</small></div>' % options,
        '<div class="field"><label for="gen-course">课程名</label>'
        '<input id="gen-course" required maxlength="80" placeholder="例如：量子力学入门">'
        '<small>会作为学习库里新建的课程目录名；同名课程已存在时不会覆盖。</small></div>',
        '<div class="field"><label for="gen-goal">学习目标 / 想解决什么</label>'
        '<textarea id="gen-goal" rows="5" required maxlength="4000" '
        'placeholder="例如：给非物理专业学生讲清楚波函数、测量和不确定性，'
        '每单元配一道能自己检查的设计题。"></textarea></div>',
        '<div class="field"><label for="gen-units">单元数</label>'
        '<select id="gen-units">'
        + "".join('<option value="%d"%s>%d 个单元</option>'
                  % (n, ' selected' if n == 6 else '', n) for n in range(3, 13))
        + '</select><small>3~12 个单元；模型会按这个数量组织内容。</small></div>',
        '<div class="actions"><button class="btn gold" id="gen-run" type="submit"%s>'
        '开始生成</button><a class="btn ghost" href="/_import">我有课件，去导入</a>'
        '<span class="hint">未配置模型时不会发送任何请求。</span></div>' % ("" if ok else " disabled"),
        '</form>',
        '<div id="gen-result" aria-live="polite" style="max-width:820px;margin-top:18px"></div>',
        '<noscript><p class="hint">生成需要启用 JavaScript；导入课件不需要。</p></noscript>',
        '<script>%s</script>' % _FORM_JS,
        ui.footer(),
    ]
    return ui.page("AI 生成新课程", "shelf", "".join(body), crumb="AI 生成课程")
