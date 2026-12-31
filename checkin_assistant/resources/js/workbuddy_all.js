// 来源：自动签到助手V1.2.exe 内嵌 JS 模板 #1（原样提取）
// 宿主替换 __MODE__ 为 sign / travel / growth / all / refresh / login / query 等，
// 通过 WebView2 在 https://www.workbuddy.cn 页面上下文执行，返回 JSON 字符串。
// 覆盖：Buddy 加油站每日签到、成长任务领奖、派猫猫旅行。

async function(){
  var MODE = '__MODE__';
  var out = { authExpired: false, error: '', account: { uid: '', uin: '', phone: '', name: '' },
    checkin: { found: false, active: true, today: false, streak: 0, daily: 0, todayCredit: 0, total: 0, code: -1, msg: '' },
    available: 0, availableOk: false,
    growth: { streakDays: 0, claimable: 0, claimed: 0, claimedCredits: 0, total: 0 },
    travel: { state: '', location: '', arriveAt: 0, serverNow: 0, reward: 0, limit: false, action: 'none', actionOk: false, actionMsg: '', claimedToday: false, claimedReward: 0 },
    actions: { checkin: '', checkinMsg: '' } };
  var H = { 'Accept': 'application/json, text/plain, */*', 'X-Client-Platform': 'web', 'Language': 'zh-CN', 'Accept-Language': 'zh-CN,zh;q=0.9' };
  async function call(method, path, body) {
    var opt = { method: method, credentials: 'include', headers: Object.assign({}, H) };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    try {
      var r = await fetch(location.origin + path, opt);
      var text = await r.text();
      var json = null;
      try { json = JSON.parse(text); } catch (e) {}
      return { http: r.status, json: json, text: String(text || '') };
    } catch (e) { return { http: -1, json: null, text: String(e && e.message ? e.message : e) }; }
  }
  async function callFirst(paths, method, body) {
    var last = null;
    for (var i = 0; i < paths.length; i++) {
      var r = await call(method, paths[i], body);
      if (r.http !== 404) return r;
      last = r;
    }
    return last || { http: 404, json: null, text: '' };
  }
  function isAuth(r) {
    if (!r) return false;
    if (r.http === 401 || r.http === 403) return true;
    var j = r.json;
    if (j) {
      if (j.error === 'invalid_token' || j.code === 401) return true;
      var s = String(j.msg || j.message || j.error_description || j.error || '');
      if (/invalid_token|session expired|登录态已失效|请重新登录|unauthenticated/i.test(s)) return true;
    }
    if (r.http === 200 && j === null && /^\s*</.test(r.text)) return true;
    return false;
  }
  function msgOf(r) {
    if (!r) return '';
    var j = r.json;
    if (j) { var m = j.msg || j.message || j.error_description || j.error; if (m) return String(m); }
    return r.text ? r.text.slice(0, 160) : ('HTTP ' + r.http);
  }
  function n(v, d) { var x = Number(v); return isFinite(x) ? x : (d || 0); }
  function findState(v) {
    if (!v || typeof v !== 'object') return null;
    if (Array.isArray(v)) { for (var i = 0; i < v.length; i++) { var r = findState(v[i]); if (r) return r; } return null; }
    if (('today_checked_in' in v) || ('streak_days' in v) || (('active' in v) && ('daily_credit' in v))) return v;
    for (var k in v) { var r2 = findState(v[k]); if (r2) return r2; }
    return null;
  }
  function parseCheckin(r) {
    var ck = out.checkin; var j = r && r.json ? r.json : null;
    if (!j) { ck.msg = msgOf(r); return; }
    var st = findState(j);
    if (st) {
      ck.found = true;
      if ('active' in st) ck.active = !!st.active;
      if ('today_checked_in' in st) ck.today = !!st.today_checked_in;
      ck.streak = n(st.streak_days, ck.streak);
      ck.daily = n(st.daily_credit, ck.daily);
      ck.todayCredit = n(st.today_credit, ck.todayCredit);
      ck.total = n(st.total_credits, ck.total);
    }
    var code = (j.code !== undefined ? j.code : (j.data && j.data.code !== undefined ? j.data.code : -1));
    ck.code = (typeof code === 'string') ? parseInt(code, 10) : code;
    var m = j.msg || j.message || j.error_description || (j.data && j.data.msg) || '';
    if (m) ck.msg = String(m);
  }
  var statusData = {};
  function applyTravel(d) {
    if (!d || typeof d !== 'object') return;
    var tr = out.travel;
    if (d.state !== undefined) tr.state = String(d.state || '');
    if (d.location && d.location.name) tr.location = String(d.location.name);
    if (d.arrive_at !== undefined) tr.arriveAt = n(d.arrive_at, tr.arriveAt);
    if (d.server_now !== undefined) tr.serverNow = n(d.server_now, 0);
    if (d.reward_credit !== undefined) tr.reward = n(d.reward_credit, tr.reward);
    tr.limit = !!d.daily_limit_reached;
  }
  try {
    // 只读状态接口并行请求，显著缩短跳转、刷新和签到前的等待时间。
    var initial = await Promise.all([
      call('GET', '/console/account'),
      callFirst(['/billing/meter/checkin-activity-status', '/v2/billing/meter/checkin-activity-status'], 'POST', {}),
      callFirst(['/billing/meter/get-user-resource-summary', '/billing/meter/get-resource-point-summary'], 'POST', {}),
      call('GET', '/activity/growth/streak'),
      call('GET', '/v2/activity/growth/tasks'),
      call('GET', '/activity/growth/buddy/travel/status')
    ]);
    var acc = initial[0], cs = initial[1], rs = initial[2], gs = initial[3], gt = initial[4], ts = initial[5];
    if (acc.http === -1 || cs.http === -1) {
      out.error = msgOf(acc.http === -1 ? acc : cs) || '网络连接失败';
      return JSON.stringify(out);
    }
    if (isAuth(acc) || isAuth(cs) || isAuth(rs) || isAuth(gs) || isAuth(gt) || isAuth(ts)) {
      out.authExpired = true;
      return JSON.stringify(out);
    }
    if (acc.http === 200 && acc.json) {
      var ad = acc.json.data || acc.json;
      if (ad && typeof ad === 'object') {
        out.account.uid = String(ad.uid || '');
        out.account.uin = String(ad.uin || '');
        out.account.phone = String(ad.phoneNumber || ad.phone || '');
        out.account.name = String(ad.nickname || ad.enterpriseUserName || ad.name || '');
      }
    }
    parseCheckin(cs);
    if (rs.http === 200 && rs.json) {
      var rj = rs.json; var rd = rj.data || {};
      var av = (rd.TotalCredits !== undefined) ? rd.TotalCredits : ((rd.data && rd.data.TotalCredits !== undefined) ? rd.data.TotalCredits : rj.TotalCredits);
      if (av !== undefined && av !== null && isFinite(Number(av))) { out.available = Number(av); out.availableOk = true; }
    }
    if (gs.http === 200 && gs.json) {
      var gd = gs.json.data || {};
      if (gd.streak && gd.streak.days !== undefined) out.growth.streakDays = n(gd.streak.days);
      else if (gd.data && gd.data.streak && gd.data.streak.days !== undefined) out.growth.streakDays = n(gd.data.streak.days);
    }
    var tasks = [];
    if (gt.http === 200 && gt.json) {
      var td = gt.json.data || {};
      tasks = td.tasks || (td.data && td.data.tasks) || [];
      if (!Array.isArray(tasks)) tasks = [];
    }
    out.growth.total = tasks.length;
    var claimable = [];
    for (var i = 0; i < tasks.length; i++) {
      var t = tasks[i] || {};
      if (String(t.accept_status || '') === 'completed' && t.has_reward !== false) claimable.push(t);
    }
    out.growth.claimable = claimable.length;
    if (ts.http === 200 && ts.json && ts.json.code === 0 && ts.json.data) { statusData = ts.json.data; applyTravel(statusData); }
    if (MODE === 'sign' || MODE === 'all') {
      if (out.checkin.found && !out.checkin.today && out.checkin.active !== false) {
        var dk = await callFirst(['/billing/meter/daily-checkin', '/v2/billing/meter/daily-checkin'], 'POST', {});
        if (isAuth(dk)) { out.authExpired = true; return JSON.stringify(out); }
        var dj = dk.json || {};
        var dcode = (dj.code !== undefined ? dj.code : (dj.data && dj.data.code !== undefined ? dj.data.code : -1));
        var dmsg = String(dj.msg || dj.message || (dj.data && dj.data.msg) || msgOf(dk) || '');
        if (dk.http === 200 && dcode === 0) { out.actions.checkin = 'ok'; out.actions.checkinMsg = dmsg; }
        else if (dcode === 10001 || /已签到|明天|再来/.test(dmsg)) { out.actions.checkin = 'already'; out.actions.checkinMsg = dmsg; }
        else if (/未开启|过期|结束|下线/.test(dmsg)) { out.actions.checkin = 'inactive'; out.actions.checkinMsg = dmsg; }
        else { out.actions.checkin = 'error'; out.actions.checkinMsg = dmsg || ('HTTP ' + dk.http); }
        var cs2 = await callFirst(['/billing/meter/checkin-activity-status', '/v2/billing/meter/checkin-activity-status'], 'POST', {});
        if (isAuth(cs2)) { out.authExpired = true; return JSON.stringify(out); }
        if (cs2.http === 200 && cs2.json) parseCheckin(cs2);
        if (out.actions.checkin === 'ok') out.checkin.today = true;
      } else if (out.checkin.found && out.checkin.today) { out.actions.checkin = 'already'; }
      else if (out.checkin.found && out.checkin.active === false) { out.actions.checkin = 'inactive'; }
    }
    if (MODE === 'travel' || MODE === 'all') {
      var state = String(out.travel.state || 'idle');
      if (state === 'arrived') {
        var cl = await call('POST', '/activity/growth/buddy/travel/claim', {});
        if (isAuth(cl)) { out.authExpired = true; return JSON.stringify(out); }
        if (cl.http === 200 && cl.json && cl.json.code === 0) {
          var cld = cl.json.data || {};
          out.travel.claimedToday = true;
          out.travel.claimedReward = n(cld.reward_credit, out.travel.reward);
          out.travel.action = 'claimed'; out.travel.actionOk = true;
          var s2 = await call('GET', '/activity/growth/buddy/travel/status');
          if (isAuth(s2)) { out.authExpired = true; return JSON.stringify(out); }
          if (s2.http === 200 && s2.json && s2.json.code === 0 && s2.json.data) { statusData = s2.json.data; applyTravel(statusData); state = String(statusData.state || 'idle'); }
          else { statusData = {}; state = 'idle'; out.travel.state = 'idle'; out.travel.arriveAt = 0; out.travel.serverNow = 0; }
        } else {
          var cm = msgOf(cl);
          if (/not arrived yet|no unclaimed travel/i.test(cm)) {
            var s3 = await call('GET', '/activity/growth/buddy/travel/status');
            if (isAuth(s3)) { out.authExpired = true; return JSON.stringify(out); }
            if (s3.http === 200 && s3.json && s3.json.code === 0 && s3.json.data) { statusData = s3.json.data; applyTravel(statusData); state = String(statusData.state || 'idle'); }
            out.travel.actionMsg = cm;
            if (state !== 'arrived') { out.travel.actionOk = true; out.travel.actionMsg = ''; }
          } else { out.travel.actionOk = false; out.travel.actionMsg = cm; }
        }
      }
      if (state === 'idle' && !statusData.daily_limit_reached && !(out.travel.actionOk === false && out.travel.actionMsg)) {
        var cg = await call('GET', '/activity/growth/buddy/travel/config');
        if (isAuth(cg)) { out.authExpired = true; return JSON.stringify(out); }
        var locs = (cg.http === 200 && cg.json && cg.json.code === 0 && cg.json.data && cg.json.data.locations) || [];
        if (locs.length > 0) {
          var pick = locs[Math.floor(Math.random() * locs.length)];
          var dp = await call('POST', '/activity/growth/buddy/travel/depart', { location_id: pick.id });
          if (isAuth(dp)) { out.authExpired = true; return JSON.stringify(out); }
          if (dp.http === 200 && dp.json && dp.json.code === 0 && dp.json.data) {
            out.travel.action = (out.travel.action === 'claimed') ? 'claimed_departed' : 'departed';
            out.travel.actionOk = true;
            applyTravel(dp.json.data);
          } else {
            var dm = msgOf(dp);
            out.travel.actionMsg = dm;
            if (/already traveling/i.test(dm)) {
              var sy = await call('GET', '/activity/growth/buddy/travel/status');
              if (isAuth(sy)) { out.authExpired = true; return JSON.stringify(out); }
              if (sy.http === 200 && sy.json && sy.json.code === 0 && sy.json.data) applyTravel(sy.json.data);
              out.travel.action = (out.travel.action === 'claimed') ? 'claimed' : 'none';
              out.travel.actionOk = true;
            } else if (/daily limit/i.test(dm) || dp.http === 429) {
              out.travel.limit = true; out.travel.actionOk = true;
            } else { out.travel.actionOk = false; }
          }
        }
      } else if (state === 'traveling') {
        out.travel.actionOk = true;
      } else if (state === 'idle' && statusData.daily_limit_reached) {
        out.travel.limit = true;
        out.travel.actionOk = true;
      }
      if (out.travel.claimedToday && out.travel.claimedReward > 0) out.travel.reward = out.travel.claimedReward;
    }
    if (MODE === 'growth' || MODE === 'all') {
      var claimed = 0, claimedCredits = 0;
      for (var ci = 0; ci < claimable.length && ci < 20; ci++) {
        var tc = String(claimable[ci].task_code || '');
        if (!tc) continue;
        var cr = await call('POST', '/activity/growth/tasks/' + encodeURIComponent(tc) + '/claim', {});
        if (isAuth(cr)) { out.authExpired = true; return JSON.stringify(out); }
        if (cr.http === 200 && cr.json && (cr.json.code === 0 || cr.json.code === undefined)) {
          claimed++;
          var crd = cr.json.data || {};
          claimedCredits += n(crd.reward_credit !== undefined ? crd.reward_credit : claimable[ci].reward_credit, 0);
        }
      }
      out.growth.claimed = claimed; out.growth.claimedCredits = claimedCredits;
      if (claimed > 0) {
        var gt2 = await call('GET', '/v2/activity/growth/tasks');
        if (gt2.http === 200 && gt2.json) {
          var td2 = gt2.json.data || {};
          var t2 = td2.tasks || (td2.data && td2.data.tasks) || [];
          if (Array.isArray(t2)) {
            out.growth.total = t2.length;
            var c2 = 0;
            for (var k = 0; k < t2.length; k++) { if (String((t2[k] || {}).accept_status || '') === 'completed' && (t2[k] || {}).has_reward !== false) c2++; }
            out.growth.claimable = c2;
          }
        }
      }
    }
  } catch (e) { out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}