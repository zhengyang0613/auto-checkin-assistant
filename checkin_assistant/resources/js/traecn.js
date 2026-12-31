// 来源：自动签到助手V1.2.exe 内嵌 JS 模板 #5（原样提取）
// 宿主替换 __MODE__ 为 login / refresh 等。
// 在 https://www.trae.cn 页面上下文执行，用网页 Cookie 换取 Cloud-IDE-JWT 并读取账号信息。

async function(){
  var MODE = '__MODE__';
  var API = 'https://api.trae.cn';
  var out = { authExpired: false, error: '', account: { uid: '', phone: '', name: '' }, token: '' };
  var H = { 'Accept': 'application/json, text/plain, */*', 'Content-Type': 'application/json', 'Accept-Language': 'zh-CN,zh;q=0.9' };
  async function call(method, path, body, extra) {
    var url = path.indexOf('http') === 0 ? path : (location.origin + path);
    var opt = { method: method, credentials: 'include', headers: Object.assign({}, H, extra || {}) };
    if (body !== undefined) opt.body = JSON.stringify(body);
    try {
      var r = await fetch(url, opt);
      var text = await r.text();
      var json = null;
      try { json = JSON.parse(text); } catch (e) {}
      return { http: r.status, json: json, text: String(text || '').slice(0, 600) };
    } catch (e) { return { http: -1, json: null, text: String(e && e.message ? e.message : e) }; }
  }
  function msgOf(r) {
    if (!r) return '';
    var j = r.json;
    if (j) {
      var m = j.msg || j.message || j.error || j.error_msg || j.Message || (j.ResponseMetadata && j.ResponseMetadata.Error && j.ResponseMetadata.Error.Message);
      if (m) return String(m);
    }
    return r.text ? r.text.slice(0, 200) : ('HTTP ' + r.http);
  }
  function isAuth(r) {
    if (!r) return false;
    if (r.http === 401 || r.http === 403) return true;
    var j = r.json;
    if (j) {
      var s = String(j.msg || j.message || j.error || j.error_msg || j.Message || '');
      if (j.error === 'invalid_token' || /token.*(expired|invalid)|登录已失效|请重新登录|unauth/i.test(s)) return true;
      if (j.ResponseMetadata && j.ResponseMetadata.Error && Number(j.ResponseMetadata.Error.Code) === 401) return true;
    }
    return false;
  }
  try {
    // 网页版登录态保存在 .trae.cn 的 Cookie 中，需用网页同款接口 api.trae.cn 换取 JWT（Cloud-IDE-JWT）；
    // 注意 www.trae.cn 上并没有 /cloudide/api/... 接口（会返回首页 HTML）
    var authBatch = await Promise.all([
      call('POST', API + '/cloudide/api/v3/common/GetUserToken', {}),
      call('POST', API + '/cloudide/api/v3/trae/CheckLogin', { GetNickNameEditStatus: true, GetUIDFusionInfo: true })
    ]);
    var tk = authBatch[0], ck = authBatch[1];
    if (tk.http === -1 || ck.http === -1) {
      out.error = msgOf(tk.http === -1 ? tk : ck) || '网络连接失败';
      return JSON.stringify(out);
    }
    if (isAuth(tk) || isAuth(ck)) { out.authExpired = true; return JSON.stringify(out); }
    var token = '';
    if (tk.http === 200 && tk.json) {
      var tr = tk.json.Result || tk.json.result || tk.json.data || {};
      token = String(tr.Token || tr.token || tk.json.Token || tk.json.token || '');
    }
    var cr = {};
    if (ck.http === 200 && ck.json) cr = ck.json.Result || ck.json.result || ck.json.data || {};
    if (cr.IsLogin === false || cr.isLogin === false) { out.authExpired = true; return JSON.stringify(out); }
    if (cr.UserID || cr.userId || cr.uid || cr.ScreenName || cr.screenName || cr.NickName || cr.nickname || cr.Name) {
      out.account.uid = String(cr.UserID || cr.userId || cr.uid || '');
      out.account.name = String(cr.ScreenName || cr.screenName || cr.NickName || cr.nickname || cr.Name || '');
      out.account.phone = String(cr.NonPlainTextMobile || cr.Mobile || cr.phone || cr.Phone || '');
    }
    if (!token) {
      try { token = localStorage.getItem('Cloud-IDE-Token') || ''; } catch (e) {}
    }
    if (!token) {
      if (!out.account.uid && !out.account.name) out.authExpired = true;
      else out.error = '未能获取 Trae CN 登录令牌，请重新登录';
      return JSON.stringify(out);
    }
    out.token = token;
    // CheckLogin 只返回 UserID，昵称与脱敏手机号需再调用 GetUserInfo（请求头 x-cloudide-token）
    var ui = await call('POST', API + '/cloudide/api/v3/trae/GetUserInfo', { ReqSource: 'IDE', IDEVersion: '3.4.35', GetUIDFusionInfo: true }, { 'x-cloudide-token': token });
    if (ui.http === 200 && ui.json) {
      var ur = ui.json.Result || ui.json.result || {};
      if (ur.UserID) out.account.uid = String(ur.UserID);
      if (ur.ScreenName) out.account.name = String(ur.ScreenName);
      if (ur.NonPlainTextMobile) out.account.phone = String(ur.NonPlainTextMobile);
    }
    // 若仍未拿到账号信息，则尝试从 JWT 载荷中读取
    if (!out.account.uid || !out.account.name) {
      try {
        var parts = token.split('.');
        if (parts.length >= 2) {
          var b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
          var pad = b64.length % 4;
          if (pad) b64 += '===='.slice(0, 4 - pad);
          var payload = JSON.parse(decodeURIComponent(escape(atob(b64))));
          if (payload) {
            if (!out.account.uid) out.account.uid = String(payload.user_id || payload.userId || payload.uid || payload.sub || payload.id || '');
            if (!out.account.name) out.account.name = String(payload.name || payload.nickname || payload.screen_name || payload.user_name || '');
          }
        }
      } catch (e2) {}
    }
  } catch (e) { out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}