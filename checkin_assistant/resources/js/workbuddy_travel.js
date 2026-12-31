// 来源：自动签到助手V1.2.exe 内嵌 JS 模板 #3（原样提取）
// 宿主替换 __MODE__ 为 login / sign / query。
// 在 https://www.workbuddy.cn 页面上下文执行，处理派猫猫旅行。

async function(){
  var MODE = '__MODE__';
  var SIGN = MODE === 'sign';
  var LOGIN = MODE === 'login';
  var H = { 'Accept': 'application/json, text/plain, */*', 'X-Client-Platform': 'web', 'Language': 'zh-CN', 'Accept-Language': 'zh-CN,zh;q=0.9' };
  var out = { authExpired: false, error: '', who: '', config: null, before: null, status: null, action: 'none', actionOk: false, actionMsg: '', reward: 0, location: '' };
  async function call(method, path, body) {
    var opt = { method: method, credentials: 'include', headers: Object.assign({}, H) };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    var r = await fetch(location.origin + path, opt);
    var text = await r.text();
    var json = null;
    try { json = JSON.parse(text); } catch (e) {}
    return { http: r.status, json: json, text: String(text || '').slice(0, 600) };
  }
  function msgOf(r) {
    if (!r) return '';
    var j = r.json;
    if (j) { var m = j.msg || j.message || j.error_description || j.error; if (m) return String(m); }
    return r.text ? r.text.slice(0, 200) : ('HTTP ' + r.http);
  }
  function isAuth(r) {
    if (!r) return false;
    if (r.http === 401) return true;
    var j = r.json;
    if (j && (j.error === 'invalid_token' || j.code === 401)) return true;
    var s = msgOf(r);
    return /invalid_token|session expired|登录态已失效|请重新登录|unauthenticated/i.test(s);
  }
  try {
    var st = await call('GET', '/activity/growth/buddy/travel/status');
    if (isAuth(st)) { out.authExpired = true; return JSON.stringify(out); }
    if (st.http !== 200 || !st.json || st.json.code !== 0 || !st.json.data) { out.error = msgOf(st); return JSON.stringify(out); }
    out.before = st.json.data;
    out.status = st.json.data;
    if (LOGIN) {
      // 只需确认登录态，随后读取昵称
    } else if (!SIGN) {
      var cq = await call('GET', '/activity/growth/buddy/travel/config');
      if (isAuth(cq)) { out.authExpired = true; return JSON.stringify(out); }
      if (cq.http === 200 && cq.json && cq.json.code === 0 && cq.json.data) out.config = { locations: cq.json.data.locations || [] };
    } else {
      var data = out.before || {};
      var state = String(data.state || 'idle');
      if (state === 'arrived') {
        var cl = await call('POST', '/activity/growth/buddy/travel/claim', {});
        if (isAuth(cl)) { out.authExpired = true; return JSON.stringify(out); }
        if (cl.http === 200 && cl.json && cl.json.code === 0) {
          out.action = 'claimed';
          out.actionOk = true;
          out.reward = Number((cl.json.data && cl.json.data.reward_credit) || data.reward_credit || 0);
          var s2 = await call('GET', '/activity/growth/buddy/travel/status');
          if (isAuth(s2)) { out.authExpired = true; return JSON.stringify(out); }
          if (s2.http === 200 && s2.json && s2.json.code === 0 && s2.json.data) { data = s2.json.data; out.status = data; state = String(data.state || 'idle'); }
          else { data = {}; out.status = null; state = 'idle'; }
        } else {
          var cm = msgOf(cl);
          if (/not arrived yet|no unclaimed travel/i.test(cm)) {
            var s3 = await call('GET', '/activity/growth/buddy/travel/status');
            if (isAuth(s3)) { out.authExpired = true; return JSON.stringify(out); }
            if (s3.http === 200 && s3.json && s3.json.code === 0 && s3.json.data) { data = s3.json.data; out.before = data; out.status = data; state = String(data.state || 'idle'); }
            out.actionMsg = cm;
            if (state !== 'arrived') { out.actionOk = true; out.actionMsg = ''; }
          } else {
            out.actionOk = false; out.actionMsg = cm; out.error = cm;
          }
        }
      }
      if (state === 'idle' && !data.daily_limit_reached && !out.error) {
        var cg = await call('GET', '/activity/growth/buddy/travel/config');
        if (isAuth(cg)) { out.authExpired = true; return JSON.stringify(out); }
        var locs = (cg.http === 200 && cg.json && cg.json.code === 0 && cg.json.data && cg.json.data.locations) || [];
        if (cg.http === 200 && cg.json && cg.json.code === 0 && cg.json.data) out.config = { locations: locs };
        if (locs.length > 0) {
          var pick = locs[Math.floor(Math.random() * locs.length)];
          out.location = pick.name || '';
          var dp = await call('POST', '/activity/growth/buddy/travel/depart', { location_id: pick.id });
          if (isAuth(dp)) { out.authExpired = true; return JSON.stringify(out); }
          if (dp.http === 200 && dp.json && dp.json.code === 0 && dp.json.data) {
            out.action = (out.action === 'claimed') ? 'claimed_departed' : 'departed';
            out.actionOk = true;
            out.status = dp.json.data;
          } else {
            var dm = msgOf(dp);
            out.actionMsg = dm;
            if (/already traveling/i.test(dm)) {
              var sy = await call('GET', '/activity/growth/buddy/travel/status');
              if (isAuth(sy)) { out.authExpired = true; return JSON.stringify(out); }
              if (sy.http === 200 && sy.json && sy.json.code === 0 && sy.json.data) out.status = sy.json.data;
              out.action = (out.action === 'claimed') ? 'claimed' : 'none';
              out.actionOk = true;
            } else if (/daily limit/i.test(dm) || dp.http === 429) {
              out.status = Object.assign({}, data, { daily_limit_reached: true });
              out.actionOk = true;
            } else {
              out.actionOk = false; out.error = dm;
            }
          }
        }
      }
    }
    try {
      var ac = await call('GET', '/console/account');
      var ad = ac.json ? (ac.json.data || ac.json) : null;
      if (ad && typeof ad === 'object') out.who = String(ad.nickname || ad.enterpriseUserName || ad.name || '');
    } catch (e2) {}
  } catch (e) {
    out.error = String(e && e.message ? e.message : e);
  }
  return JSON.stringify(out);
}