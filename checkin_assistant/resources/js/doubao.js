// 来源：自动签到助手V1.2.exe 内嵌 JS 模板 #4（原样提取）
// 宿主替换 __MODE__ 为 login / sign / refresh。
// 在 https://www.doubao.com 页面上下文执行，调用 /alice/... 活动接口领取每日签到积分。

async function(){
  var MODE = '__MODE__';
  var out = { authExpired: false, error: '', loginOk: false, account: { uid: '', phone: '', name: '' },
    checkin: { found: false, today: false, reward: 0, groupCode: '', campaignCode: '', msg: '' },
    actions: { checkin: '', checkinMsg: '' } };
  var H = { 'Accept': 'application/json, text/plain, */*', 'Content-Type': 'application/json', 'Accept-Language': 'zh-CN,zh;q=0.9' };
  // 豆包桌面版活动页（www.doubao.com/pc/agent-explore）使用这组查询参数与版本号；
  // 版本号过低时服务端只返回精简活动（无「每日签到」任务），必须与桌面版 UA 中的版本保持一致
  var Q = 'version_code=20800&language=zh&device_platform=web&doubao_device_platform=web&aid=497858&real_aid=497858&pkg_type=release_version&device_id=&pc_version=2.41.16&doubao_pc_version=5.77.60&region=CN&sys_region=CN&os=windows&samantha_web=1&web_platform=desktop&use-olympus-account=1&runtime_version=5.77.60&runtime=web';
  async function call(method, path, body) {
    var opt = { method: method, credentials: 'include', headers: Object.assign({}, H) };
    if (body !== undefined) opt.body = JSON.stringify(body);
    try {
      var r = await fetch(location.origin + path + (path.indexOf('?') >= 0 ? '&' : '?') + Q, opt);
      var text = await r.text();
      var json = null;
      try { json = JSON.parse(text); } catch (e) {}
      return { http: r.status, json: json, text: String(text || '').slice(0, 600) };
    } catch (e) { return { http: -1, json: null, text: String(e && e.message ? e.message : e) }; }
  }
  function msgOf(r) {
    if (!r) return '';
    var j = r.json;
    if (j) { var m = j.msg || j.message || j.error || j.error_msg; if (m) return String(m); }
    return r.text ? r.text.slice(0, 200) : ('HTTP ' + r.http);
  }
  function isAuth(r) {
    if (!r) return false;
    if (r.http === 401 || r.http === 403) return true;
    var j = r.json;
    if (j) {
      var c = Number(j.code);
      var s = String(j.msg || j.message || (j.error && j.error.message) || j.error || j.error_msg || '');
      if (j.error === 'invalid_token' || c === 401 || c === 403 || c === 710012001 || c === 710012002) return true;
      if (/请先登录|请重新登录|登录已过期|登录已失效|未登录|登录后|login invalid|session expired|unauthenticated|not logged/i.test(s)) return true;
    }
    if (r.http === 200 && j === null && /^\s*</.test(r.text)) return true;
    return false;
  }
  function num(v, d) { var x = Number(v); return isFinite(x) ? x : (d || 0); }
  function findDaily(v) {
    if (!v || typeof v !== 'object') return null;
    if (Array.isArray(v)) {
      for (var i = 0; i < v.length; i++) { var r = findDaily(v[i]); if (r) return r; }
      return null;
    }
    if (v.daily_checkin && typeof v.daily_checkin === 'object') return v;
    for (var k in v) { var r2 = findDaily(v[k]); if (r2) return r2; }
    return null;
  }
  function rewardOf(task) {
    var dc = task.daily_checkin || {};
    var total = 0, has = false;
    var rs = task.reward_summaries;
    if (Array.isArray(rs) && rs.length > 0) {
      for (var i = 0; i < rs.length; i++) {
        var y = Number((rs[i] || {}).reward_amount);
        if (isFinite(y)) { total += y; has = true; }
      }
    } else if (dc.reward && dc.reward.reward_amount !== undefined) {
      var x = Number(dc.reward.reward_amount);
      if (isFinite(x)) { total += x; has = true; }
    }
    return has ? total : 0;
  }
  try {
    // 账号信息（仅用于列表展示）：self_brief 返回昵称与账号 ID；
    // profile/self 在网页端常返回 710010202，仅作兜底；手机号通过 get_account_info 补充（仅用于去重，界面不显示）
    var accountBatch = await Promise.all([
      call('POST', '/alice/profile/self_brief', { avatar_format: 'png' }),
      call('POST', '/alice/profile/self', { visit_id: '', avatar_format: 'png' }),
      call('POST', '/alice/user/get_account_info', {})
    ]);
    if (accountBatch.some(isAuth)) { out.authExpired = true; return JSON.stringify(out); }
    var sb = accountBatch[0], pr = accountBatch[1], ai = accountBatch[2];
    if (sb.http === 200 && sb.json && Number(sb.json.code) === 0) {
      var pb = (sb.json.data || {}).profile_brief || {};
      out.account.uid = String(pb.entity_id || pb.user_id_str || pb.id || '');
      out.account.name = String(pb.nickname || pb.screen_name || pb.user_name || pb.name || '');
    }
    if (!out.account.uid || !out.account.name) {
      if (pr.http === 200 && pr.json && Number(pr.json.code) === 0) {
        var pj = pr.json;
        var d = pj.data || pj;
        if (d && typeof d === 'object') {
          if (!out.account.uid) out.account.uid = String(d.user_id_str || d.user_id || d.uid || d.id || '');
          if (!out.account.name) out.account.name = String(d.nickname || d.screen_name || d.user_name || d.name || d.nick_name || '');
          if (!out.account.phone) out.account.phone = String(d.mobile || d.phone || d.phone_number || '');
          if (d.user && typeof d.user === 'object') {
            if (!out.account.uid) out.account.uid = String(d.user.user_id_str || d.user.user_id || d.user.uid || '');
            if (!out.account.name) out.account.name = String(d.user.nickname || d.user.name || '');
            if (!out.account.phone) out.account.phone = String(d.user.mobile || d.user.phone || '');
          }
        }
      }
    }
    if (!out.account.phone) {
      if (ai.http === 200 && ai.json && Number(ai.json.code) === 0 && ai.json.data) {
        var b = ai.json.data.base_account_info || {};
        if (b.mobile) out.account.phone = String(b.mobile);
        if (!out.account.uid && b.user_id_str) out.account.uid = String(b.user_id_str);
        if (!out.account.name && b.nickname) out.account.name = String(b.nickname);
      }
    }
    // 并行查询三个活动组，再按 v3 → v2 → v1 的优先级采用第一个有效结果。
    var groups = ['pc_incentive_task_mvp_v3', 'pc_incentive_task_mvp_v2', 'pc_incentive_task_mvp_v1'];
    var task = null, usedGroup = '', lastErr = '', detailOk = false;
    var detailResults = await Promise.all(groups.map(function(g) {
      return call('POST', '/alice/ug/campaign/v3/detail/', { campaign_group_code: g });
    }));
    var networkError = '';
    for (var gi = 0; gi < groups.length; gi++) {
      var dr = detailResults[gi];
      if (isAuth(dr)) { out.authExpired = true; return JSON.stringify(out); }
      if (dr.http === -1) { if (!networkError) networkError = msgOf(dr) || '网络连接失败'; continue; }
      if (dr.http === 200 && dr.json) {
        var dj = dr.json;
        var code = Number(dj.code);
        var dmsg = String(dj.msg || dj.message || '');
        var okCode = (dj.code === undefined || isNaN(code) || code === 0 || code === 200);
        if (okCode) {
          detailOk = true;
          var found = findDaily(dj.data || {});
          if (found) { task = found; usedGroup = groups[gi]; break; }
        } else {
          if (!detailOk) lastErr = dmsg;
          if (code === 710012001 || code === 710012002 || /登录已过期|请重新登录|login invalid|unauth/i.test(dmsg)) { out.authExpired = true; return JSON.stringify(out); }
        }
      }
    }
    if (!detailOk && networkError) { out.error = networkError; return JSON.stringify(out); }
    if (task) {
      var dc = task.daily_checkin || {};
      out.checkin.found = true;
      out.checkin.today = !!dc.checked_in_today;
      out.checkin.reward = rewardOf(task);
      out.checkin.groupCode = String(task.campaign_group_code || usedGroup);
      out.checkin.campaignCode = String(task.campaign_code || 'daily_signin');
      if (dc.checked_in_today) out.actions.checkin = 'already';
      if (MODE === 'sign' && !out.checkin.today) {
        var ck = await call('POST', '/alice/ug/campaign/landing/checkin', { scene: out.checkin.groupCode });
        if (isAuth(ck)) { out.authExpired = true; return JSON.stringify(out); }
        var cj = ck.json || {};
        var ccode = Number(cj.code);
        var okc = (cj.code === undefined || isNaN(ccode) || ccode === 0 || ccode === 200);
        var cmsg = String(cj.msg || cj.message || msgOf(ck) || '');
        var cd = cj.data || {};
        // 与网页端一致：成功要求 code 为成功且 data.checked_in 为真
        var done = (cd.checked_in === true || cd.checked_in === 1 || cd.checked_in === undefined);
        if (okc && done) {
          out.actions.checkin = 'ok';
          out.checkin.today = true;
          out.actions.checkinMsg = cmsg;
        } else if (/已签到|已领取|已经签到|already|重复/.test(cmsg)) {
          out.actions.checkin = 'already';
          out.checkin.today = true;
          out.actions.checkinMsg = cmsg;
        } else {
          out.actions.checkin = 'error';
          out.actions.checkinMsg = cmsg || ('HTTP ' + ck.http);
        }
      }
    } else {
      out.checkin.msg = detailOk ? '未找到每日签到任务（活动可能未开放或当前账号不在活动范围）'
                                 : (lastErr || '未找到每日签到任务（活动可能未开放或当前账号不在活动范围）');
      if (MODE === 'sign') {
        out.actions.checkin = 'error';
        out.actions.checkinMsg = out.checkin.msg;
      } else if (MODE !== 'login') {
        out.error = out.checkin.msg;
      }
    }
    if (MODE === 'login') {
      var logged = !!(out.account.uid || out.account.name || out.account.phone || task || detailOk);
      out.loginOk = logged;
      if (!logged) out.authExpired = true;
    }
  } catch (e) { out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}