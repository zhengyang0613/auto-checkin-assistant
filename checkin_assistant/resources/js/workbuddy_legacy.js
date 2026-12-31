// 来源：自动签到助手V1.2.exe 内嵌 JS 模板 #2（原样提取，含宿主占位符）
// 宿主替换 /*SEED*/ 为 [localStorageKey, tokenRaw]，
// 替换 /*SIGN_CALL*/ 为 out.signResp = await call("/v2/billing/meter/daily-checkin");（仅签到模式）
// 目标站点：旧版 codebuddy.cn Buddy 加油站。

async function(){
  var seed = /*SEED*/;
  var out = { who: '', tokenKey: '', tokenRaw: '', statusResp: null, signResp: null, error: '' };
  function b64url(s){ s = String(s).replace(/-/g,'+').replace(/_/g,'/'); while (s.length % 4) s += '='; return s; }
  function decodePayload(token){
    try {
      var p = String(token).split('.');
      if (p.length < 2) return null;
      var bin = atob(b64url(p[1]));
      var bytes = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return JSON.parse(new TextDecoder('utf-8').decode(bytes));
    } catch (e) { return null; }
  }
  function tokenFromRaw(raw){
    raw = String(raw || '');
    if (!raw) return null;
    var cand = '';
    if (raw.charAt(0) === '{') {
      try {
        var o = JSON.parse(raw);
        if (o && typeof o === 'object') {
          if (typeof o.access_token === 'string') cand = o.access_token;
          else if (typeof o.accessToken === 'string') cand = o.accessToken;
          else if (typeof o.token === 'string') cand = o.token;
        }
      } catch (e) {}
    } else if (raw.split('.').length === 3) {
      cand = raw;
    }
    if (!cand || cand.split('.').length !== 3) return null;
    var pl = decodePayload(cand);
    if (pl && (!pl.exp || pl.exp * 1000 > Date.now() - 60000)) return { token: cand, claims: pl };
    return null;
  }
  function findToken(){
    try {
      for (var i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i);
        var v = localStorage.getItem(k);
        if (!v) continue;
        var r = tokenFromRaw(v);
        if (r) return { key: k, raw: v, token: r.token, claims: r.claims };
      }
    } catch (e) {}
    return null;
  }
  var found = findToken();
  if (!found && seed && seed[0] && seed[1]) {
    try { localStorage.setItem(seed[0], seed[1]); } catch (e) {}
    found = findToken();
    if (!found) {
      var sr = tokenFromRaw(seed[1]);
      if (sr) found = { key: seed[0], raw: String(seed[1]), token: sr.token, claims: sr.claims };
    }
  }
  if (found && found.claims) {
    var cl = found.claims;
    out.who = cl.name || cl.nickname || cl.preferred_username || cl.phone_number || cl.email || cl.sub || '';
    out.tokenKey = found.key || '';
    out.tokenRaw = found.raw || '';
  }
  async function post(path, token){
    var headers = { 'Content-Type': 'application/json', 'Accept': 'application/json' };
    if (token) headers['Authorization'] = 'Bearer ' + token;
    var res = await fetch(location.origin + path, { method: 'POST', credentials: 'include', headers: headers });
    var text = await res.text();
    var parsed = null;
    try { parsed = JSON.parse(text); } catch (e) {}
    return { status: res.status, body: String(text || '').slice(0, 12000), json: parsed };
  }
  async function call(path){
    var r = await post(path, '');
    if (r.status === 401 && found && found.token) {
      try { var r2 = await post(path, found.token); if (r2.status !== 401) r = r2; } catch (e) {}
    }
    return r;
  }
  try {
    /*SIGN_CALL*/
    out.statusResp = await call('/v2/billing/meter/checkin-activity-status');
  } catch (e) {
    out.error = String(e && e.message ? e.message : e);
  }
  return JSON.stringify(out);
}