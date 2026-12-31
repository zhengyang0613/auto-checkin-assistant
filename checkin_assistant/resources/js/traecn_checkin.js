// 重建模板（非原程序内嵌）：Trae CN 每日签到积分
// 依据原程序字符串表还原：
//   api.trae.cn/trae/api/v2 + /ug/checkin_credits/status + /ug/checkin_credits/claim
//   req_source / deviceId / checked_in / did_checked_in / extra_credits / require_usage
// 登录态由 05 号原样模板同款方式换取（Cloud-IDE-JWT），随后调用积分接口。
// MODE: login / sign / refresh
async function(){
  var MODE = '__MODE__';
  var API = 'https://api.trae.cn';
  var out = { authExpired: false, error: '', account: { uid: '', phone: '', name: '' }, token: '',
    checked_in: false, did_checked_in: false, credits: 0, extra_credits: 0,
    action: 'none', actionMsg: '', require_usage: false, usage: null };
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
      return { http: r.status, json: json, text: String(text || '').slice(0, 800) };
    } catch (e) { return { http: -1, json: null, text: String(e && e.message ? e.message : e) }; }
  }
  async function callApi(method, path, body, extra) {
    var url = path.indexOf('http') === 0 ? path : (API + path);
    var opt = { method: method, credentials: 'include', headers: Object.assign({}, H, extra || {}) };
    if (body !== undefined) opt.body = JSON.stringify(body);
    try {
      var r = await fetch(url, opt);
      var text = await r.text();
      var json = null;
      try { json = JSON.parse(text); } catch (e) {}
      return { http: r.status, json: json, text: String(text || '').slice(0, 800) };
    } catch (e) { return { http: -1, json: null, text: String(e && e.message ? e.message : e) }; }
  }
  function msgOf(r) {
    if (!r) return '';
    var j = r.json;
    if (j) {
      var m = j.msg || j.message || j.error || j.error_msg || j.Message ||
        (j.ResponseMetadata && j.ResponseMetadata.Error && j.ResponseMetadata.Error.Message);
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
      if (j.error === 'invalid_token' || j.error === 'invalid_token_error' || /token.*(expired|invalid)|登录已失效|请重新登录|unauth/i.test(s)) return true;
      if (j.ResponseMetadata && j.ResponseMetadata.Error && Number(j.ResponseMetadata.Error.Code) === 401) return true;
    }
    return false;
  }
  function deviceId() {
    try {
      var m = (document.cookie || '').match(/(?:^|;\s*)(?:[^=;]*device[^=;]*|did)=([^;]+)/i);
      if (m) return decodeURIComponent(m[1]);
    } catch (e) {}
    try {
      var v = localStorage.getItem('deviceId') || localStorage.getItem('__device_id__') || localStorage.getItem('trae_device_id') || '';
      if (v) return v;
    } catch (e) {}
    return '';
  }
  function unwrap(j) {
    if (!j || typeof j !== 'object') return {};
    var d = j.data !== undefined ? j.data : (j.Result !== undefined ? j.Result : (j.result !== undefined ? j.result : j));
    if (d && typeof d === 'object' && d.data && typeof d.data === 'object' &&
        d.checked_in === undefined && d.did_checked_in === undefined && d.credits === undefined) d = d.data;
    return d || {};
  }
  try {
    // 1) 用网页登录态换取 Cloud-IDE JWT
    var tk = await call('POST', '/cloudide/api/v3/common/GetUserToken', {});
    if (tk.http === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
    if (isAuth(tk)) { out.authExpired = true; return JSON.stringify(out); }
    var token = '';
    if (tk.http === 200 && tk.json) {
      var tr = tk.json.Result || tk.json.result || tk.json.data || {};
      token = String(tr.Token || tr.token || tk.json.Token || tk.json.token || '');
    }
    if (!token) { try { token = localStorage.getItem('Cloud-IDE-Token') || ''; } catch (e) {} }
    if (!token) { out.authExpired = true; return JSON.stringify(out); }
    out.token = token;

    // 2) 账号信息
    var ui = await call('POST', '/cloudide/api/v3/trae/GetUserInfo',
      { ReqSource: 'IDE', IDEVersion: '3.4.35', GetUIDFusionInfo: true }, { 'x-cloudide-token': token });
    if (ui.http === 200 && ui.json) {
      var ur = ui.json.Result || ui.json.result || {};
      if (ur.UserID) out.account.uid = String(ur.UserID);
      if (ur.ScreenName) out.account.name = String(ur.ScreenName);
      if (ur.NonPlainTextMobile) out.account.phone = String(ur.NonPlainTextMobile);
    }
    if (MODE === 'login') return JSON.stringify(out);

    // 3) 签到积分状态 / 领取
    var HD = { 'x-cloudide-token': token, 'token': token, 'req_source': 'ide', 'x-device-id': deviceId(), 'deviceId': deviceId() };
    var st = await callApi('POST', '/trae/api/v2/ug/checkin_credits/status', {}, HD);
    if (isAuth(st)) { out.authExpired = true; return JSON.stringify(out); }
    if (st.http !== 200 || !st.json) { out.error = msgOf(st) || ('HTTP ' + st.http); return JSON.stringify(out); }
    var sj = st.json;
    var sd = unwrap(sj);
    out.checked_in = !!(sd.checked_in || sd.did_checked_in);
    out.did_checked_in = !!sd.did_checked_in;
    out.credits = Number(sd.credits !== undefined ? sd.credits : (sd.total_credits !== undefined ? sd.total_credits : 0)) || 0;
    out.extra_credits = Number(sd.extra_credits || 0) || 0;
    out.require_usage = !!sd.require_usage;
    var scode = Number(sj.code !== undefined ? sj.code : (sj.Result && sj.Result.Code !== undefined ? sj.Result.Code : 0));
    if (!(sj.code === undefined || sj.code === 0 || sj.code === 200 || scode === 0)) {
      var emsg = msgOf(st) || '签到活动当前未开启';
      if (/未开启|未开始|已结束|活动不存在|not open/i.test(emsg)) { out.action = 'inactive'; out.actionMsg = emsg; }
      else { out.error = emsg; }
      return JSON.stringify(out);
    }
    if (MODE === 'sign' && !out.checked_in) {
      var cl = await callApi('POST', '/trae/api/v2/ug/checkin_credits/claim', {}, HD);
      if (isAuth(cl)) { out.authExpired = true; return JSON.stringify(out); }
      var cj = cl.json || {};
      var cd = unwrap(cj);
      var cmsg = String(cj.msg || cj.message || msgOf(cl) || '');
      var ccode = Number(cj.code !== undefined ? cj.code : (cj.Result && cj.Result.Code !== undefined ? cj.Result.Code : 0));
      var okc = (cl.http === 200 && (cj.code === undefined || cj.code === 0 || cj.code === 200 || ccode === 0));
      if (okc) {
        out.action = 'ok';
        out.checked_in = true;
        out.actionMsg = cmsg;
        out.credits = Number(cd.credits !== undefined ? cd.credits : (cd.total_credits !== undefined ? cd.total_credits : out.credits)) || out.credits;
        out.extra_credits = Number(cd.extra_credits !== undefined ? cd.extra_credits : out.extra_credits) || out.extra_credits;
      } else if (/already|已签|今日已|重复/i.test(cmsg)) {
        out.action = 'already';
        out.checked_in = true;
        out.actionMsg = cmsg;
      } else if (/当前参与用户太多|rate limit|too many/i.test(cmsg)) {
        out.action = 'error';
        out.actionMsg = '当前参与用户太多，请稍后再试';
      } else if (/未开启|未开始|已结束|活动不存在/i.test(cmsg)) {
        out.action = 'inactive';
        out.actionMsg = cmsg;
      } else {
        out.action = 'error';
        out.actionMsg = cmsg || ('HTTP ' + cl.http);
      }
    } else if (MODE === 'sign' && out.checked_in) {
      out.action = 'already';
    } else {
      out.action = out.checked_in ? 'already' : 'none';
    }
  } catch (e) { out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}
