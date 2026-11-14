"""AI settings page; credentials are never rendered or returned to the browser."""
import ai_config
import ui


def render(lib):
    state = ai_config.public(lib)
    body = '''<section class="hero"><div class="kicker">学习工具</div><h1>AI 设置</h1>
<p>选择学习库默认使用的 AI。问答、导读、笔记、课程任务和刷题校对都会跟随；课件内也可单次选择来源。</p></section>
<section class="card" style="max-width:680px;padding:24px">
<form id="ai-settings-form">
<div class="field"><label for="ai-backend">默认 AI 来源</label><select id="ai-backend">
<option value="codex">GPT 订阅</option><option value="deepseek">DeepSeek API（按量计费）</option></select></div>
<div class="field"><label for="deepseek-key">DeepSeek API Key</label>
<input id="deepseek-key" type="password" autocomplete="off" spellcheck="false" maxlength="512" placeholder="粘贴密钥；留空保留已有密钥">
<small id="deepseek-key-state"></small></div>
<p>DeepSeek Flash 支持文字、公式和课件图片。密钥用当前 Windows 用户加密保存在本机，不会回显到网页。</p>
<p>DeepSeek 按 API 余额扣费，继续受学习库每月 ￥20 预算限制。不会因 GPT 额度不足自动切换，也不会在失败后自动重发。</p>
<p><a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noopener noreferrer">获取 DeepSeek API Key</a> · <a href="https://api-docs.deepseek.com/zh-cn/quick_start/pricing/" target="_blank" rel="noopener noreferrer">查看官方价格</a></p>
<button class="btn primary" type="submit">保存设置</button>
<p id="ai-settings-status" role="status" aria-live="polite">保存设置不会发起模型调用，余额与真实连通需在使用时确认。</p>
</form></section>
<script>
(() => {
  const form=document.getElementById('ai-settings-form'),backend=document.getElementById('ai-backend');
  const key=document.getElementById('deepseek-key'),status=document.getElementById('ai-settings-status');
  function show(s){backend.value=s.backend;document.getElementById('deepseek-key-state').textContent=
    (s.deepseek_configured?'已配置 · ':'未配置 · ')+s.key_source+'；此处不代表余额或网络已验证。';
    if(s.settings_error)status.textContent=s.settings_error;}
  show(SETTINGS_DATA);
  form.addEventListener('submit',async event=>{
    event.preventDefault();const button=form.querySelector('button');button.disabled=true;status.textContent='正在保存…';
    try{
      const response=await fetch('/api/ai-settings',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({backend:backend.value,api_key:key.value})});
      const result=await response.json();if(!result.ok)throw Error(result.msg||'保存失败');
      key.value='';show(result.settings);status.textContent='已保存。默认来源：'+(result.settings.backend==='deepseek'?'DeepSeek API':'GPT 订阅')+'。重新打开其他学习页面即可使用。';
    }catch(error){status.textContent=error.message;}finally{button.disabled=false;}
  });
})();
</script>'''
    import json
    body = body.replace('SETTINGS_DATA', json.dumps(state, ensure_ascii=False).replace('<', '\\u003c'))
    return ui.page('AI 设置', 'settings', body, crumb='AI 设置')
