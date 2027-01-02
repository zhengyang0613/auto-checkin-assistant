// 重建模板（非原程序内嵌）：V2free（SSPanel 面板）每日签到
// 站点：https://w1.soxo.top/user
// 接口：POST /user/checkin → JSON { ret, msg, unflowtraffic, traffic, trafficInfo }（ret=1 成功，0 已签到/失败）
// 登录态：GET /user 携带 Cookie；未登录会 302 到 /auth/login
// MODE: login / query / sign
//
// 说明：
//  - 站点在 Cloudflare 后面，偶尔会返回 503 / 人机验证 HTML 而不是 JSON：
//    识别到验证页时返回 challenge=true，由 Python 侧等待片刻后重新导航再试（最多 2 次）；
//    普通 503（非验证页）与「请求过于频繁」在页面内退避重试。
//  - 用户页的流量文案为「主套餐剩余:[VIP2] 85.55GB」，同时兼容旧版「剩余流量 xx GB」。
async function(){
  var MODE = '__MODE__';
  var out = { authExpired: false, challenge: false, error: '', email: '', name: '', checkedToday: false,
    lastCheckin: '', reward: '', traffic: '', unflow: 0, action: 'none', actionMsg: '' };
  function pad(n){ return n < 10 ? '0' + n : '' + n; }
  var now = new Date();
  var today = now.getFullYear() + '-' + pad(now.getMonth() + 1) + '-' + pad(now.getDate());
  function sleep(ms){ return new Promise(function(res){ setTimeout(res, ms); }); }
  function textOf(html){
    try { var d = document.createElement('div'); d.innerHTML = html; return (d.textContent || '').replace(/\s+/g, ' ').trim(); }
    catch(e){ return String(html || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' '); }
  }
  // Cloudflare 人机验证页 / 网关错误页（返回 HTML 而不是 JSON）
  function looksLikeChallenge(text, status){
    var s = String(text || '').slice(0, 6000);
    if (/just a moment|checking your browser|challenge-platform|cf-chl|__cf_chl|cf_chl_opt|Enable JavaScript and cookies to continue|Attention Required! \| Cloudflare|Sorry, you have been blocked/i.test(s)) return true;
    if ((status === 503 || status === 403 || status === 429) && /<html[\s>]|<!DOCTYPE/i.test(s) && !/上次签到|剩余|用户中心/.test(s)) return true;
    return false;
  }
  async function getPage(){
    try {
      var r = await fetch('/user', { credentials: 'include', headers: { 'Accept': 'text/html,application/xhtml+xml', 'Cache-Control': 'no-cache' } });
      var t = await r.text();
      return { url: r.url || '', status: r.status, text: t, challenge: looksLikeChallenge(t, r.status) };
    } catch(e){ return { url: '', status: -1, text: String(e && e.message ? e.message : e), challenge: false }; }
  }
  function parsePage(p){
    var res = { authExpired: false, text: '', email: '', name: '', checked: false, lastCheckin: '', reward: '', traffic: '' };
    if (p.status === -1) return res;
    res.text = textOf(p.text);
    if ((p.url && p.url.indexOf('/auth/login') >= 0) || /确认登录|忘记密码|两步验证码/.test(res.text)) { res.authExpired = true; return res; }
    var m = res.text.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/);
    if (m) res.email = m[0];
    var n = res.text.match(/用户中心\s*[·•]\s*([^\s]+)/);
    if (n) res.name = n[1];
    var lc = res.text.match(/上次签到[：:\s]*(\d{4}-\d{2}-\d{2}(?:\s+\d{2}:\d{2}:\d{2})?)/);
    if (lc) res.lastCheckin = lc[1];
    var rm = res.text.match(/获得了\s*([0-9.]+\s*[KMG]?B)\s*流量/i);
    if (rm) res.reward = rm[1].replace(/\s+/g, '');
    var tm = res.text.match(/主套餐剩余\s*[:：]?\s*(?:\[[^\]]{1,24}\]\s*)?([0-9.]+\s*[KMGT]?B)/i)
          || res.text.match(/剩余流量[^0-9]{0,16}([0-9.]+\s*[KMGT]?B)/i)
          || res.text.match(/剩余\s*[:：]\s*(?:\[[^\]]{1,24}\]\s*)?([0-9.]+\s*[KMGT]?B)/i);
    if (tm) res.traffic = tm[1].replace(/\s+/g, '');
    var lastDate = (res.lastCheckin || '').slice(0, 10);
    if (lastDate) res.checked = (lastDate === today);
    else res.checked = /已签到/.test(res.text) && !/未签到|立即签到|点击签到|去签到/.test(res.text);
    return res;
  }
  // 提交签到：普通 503 / 网络抖动 / 限频在页面内退避重试；验证页返回 { challenge: true }
  async function postCheckin(){
    var lastStatus = 0, lastErr = '';
    for (var attempt = 1; attempt <= 3; attempt++) {
      var r, t;
      try {
        r = await fetch('/user/checkin', {
          method: 'POST', credentials: 'include',
          headers: { 'Accept': 'application/json, text/javascript, */*; q=0.01', 'X-Requested-With': 'XMLHttpRequest' }
        });
        t = await r.text();
      } catch(e) {
        lastErr = String(e && e.message ? e.message : e);
        if (attempt < 3) { await sleep(2000 * attempt); continue; }
        return { error: '签到请求失败：' + lastErr };
      }
      lastStatus = r.status;
      if (looksLikeChallenge(t, r.status)) return { challenge: true, status: r.status };
      var j = null; try { j = JSON.parse(t); } catch(e){}
      if (!j) {
        if (/auth\/login|确认登录|loginForm/.test(t)) return { authExpired: true };
        lastErr = 'HTTP ' + r.status;
        if (attempt < 3) { await sleep(2000 * attempt); continue; }
        return { error: '签到接口返回异常（HTTP ' + r.status + '）' };
      }
      var ret0 = Number(j.ret);
      var msg0 = String(j.msg || '');
      if (ret0 !== 1 && /频繁|稍后再试|稍后重试/.test(msg0) && attempt < 3) {
        await sleep(8000);
        continue;
      }
      return { json: j };
    }
    return { error: '签到接口返回异常（HTTP ' + lastStatus + '）' };
  }
  try {
    if (MODE === 'login') {
      var p = await getPage();
      if (p.status === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
      if (p.challenge) { out.challenge = true; out.error = '站点返回 503 人机验证'; return JSON.stringify(out); }
      var info = parsePage(p);
      if (info.authExpired) { out.authExpired = true; return JSON.stringify(out); }
      out.email = info.email; out.name = info.name || info.email;
      out.lastCheckin = info.lastCheckin; out.checkedToday = info.checked; out.traffic = info.traffic;
      return JSON.stringify(out);
    }
    if (MODE === 'query') {
      var p2 = await getPage();
      if (p2.status === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
      if (p2.challenge) { out.challenge = true; out.error = '站点返回 503 人机验证'; return JSON.stringify(out); }
      var info2 = parsePage(p2);
      if (info2.authExpired) { out.authExpired = true; return JSON.stringify(out); }
      out.email = info2.email; out.name = info2.name || info2.email;
      out.checkedToday = info2.checked; out.lastCheckin = info2.lastCheckin;
      out.reward = info2.reward; out.traffic = info2.traffic;
      return JSON.stringify(out);
    }
    if (MODE === 'sign') {
      var p3 = await getPage();
      if (p3.status === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
      if (p3.challenge) { out.challenge = true; out.error = '站点返回 503 人机验证'; return JSON.stringify(out); }
      var info3 = parsePage(p3);
      if (info3.authExpired) { out.authExpired = true; return JSON.stringify(out); }
      out.email = info3.email; out.name = info3.name || info3.email;
      out.lastCheckin = info3.lastCheckin; out.traffic = info3.traffic;
      if (info3.checked) {
        out.checkedToday = true; out.action = 'already';
        out.actionMsg = '今日已签到，无需重复签到';
        return JSON.stringify(out);
      }
      var post = await postCheckin();
      if (post.challenge) { out.challenge = true; out.error = '签到请求返回 503 人机验证'; return JSON.stringify(out); }
      if (post.authExpired) { out.authExpired = true; return JSON.stringify(out); }
      if (post.error) { out.action = 'error'; out.actionMsg = post.error; return JSON.stringify(out); }
      var j = post.json;
      var ret = Number(j.ret);
      var msg = String(j.msg || '');
      out.actionMsg = msg;
      if (j.unflowtraffic !== undefined) out.unflow = Number(j.unflowtraffic) || 0;
      if (j.traffic) out.traffic = String(j.traffic);
      if (ret === 1) {
        out.action = 'ok'; out.checkedToday = true; out.reward = msg; out.lastCheckin = today;
      } else if (/已经签到|已签到|已经签过|重复|明天|already/i.test(msg)) {
        out.action = 'already'; out.checkedToday = true;
      } else {
        out.action = 'error';
      }
      // 签到后再读一次用户页，刷新“上次签到时间 / 剩余流量”
      var p4 = await getPage();
      if (p4.status === 200 && !p4.challenge) {
        var info4 = parsePage(p4);
        if (!info4.authExpired) {
          if (info4.lastCheckin) out.lastCheckin = info4.lastCheckin;
          if (info4.traffic) out.traffic = info4.traffic;
          if (info4.reward && !out.reward) out.reward = info4.reward;
          out.checkedToday = out.checkedToday || info4.checked;
          if (!out.email) out.email = info4.email;
        }
      }
      return JSON.stringify(out);
    }
  } catch(e){ out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}
