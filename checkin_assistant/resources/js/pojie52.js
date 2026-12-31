// 重建模板（非原程序内嵌）：吾爱破解「每日签到红包」任务
// 依据原程序字符串表还原流程：
//   home.php?mod=task / home.php?mod=task&item=done / do=apply / "完成于 YYYY-MM-DD"
// 在已登录的 www.52pojie.cn 页面上下文执行，MODE: query / sign
async function(){
  var MODE = '__MODE__';
  var out = { authExpired: false, error: '', found: false, taskId: '', title: '',
    already: false, done: false, doneDate: '', action: 'none', actionMsg: '' };
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  var d = new Date();
  var today = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  function get(url) {
    return fetch(url, { credentials: 'include', headers: { 'Accept': 'text/html,application/xhtml+xml' } })
      .then(function (r) { return r.text().then(function (t) { return { http: r.status, text: String(t || '') }; }); })
      .catch(function (e) { return { http: -1, text: String(e && e.message ? e.message : e) }; });
  }
  function notLogged(html) {
    return /您需要先登录才能继续本操作|请先登录后才能继续本操作/.test(html) ||
      (/member\.php\?mod=logging&action=login/.test(html) && !/home\.php\?mod=task/.test(html));
  }
  function findSignTask(html) {
    var doc = new DOMParser().parseFromString(html, 'text/html');
    var links = doc.querySelectorAll('a[href*="do=apply"]');
    var fallback = null;
    for (var i = 0; i < links.length; i++) {
      var a = links[i];
      var href = a.getAttribute('href') || '';
      var m = href.match(/[?&]id=(\d+)/);
      if (!m) continue;
      var title = (a.textContent || '').replace(/\s+/g, ' ').trim();
      var row = a.closest('tr,li,dl,dd,div,p');
      var rowText = row ? (row.textContent || '').replace(/\s+/g, ' ') : '';
      var item = { id: m[1], title: title || rowText.slice(0, 30) };
      if (/签到/.test(title)) return item;
      if (!fallback && /每日签到|签到红包|红包任务/.test(rowText)) fallback = item;
    }
    return fallback;
  }
  function findDoneDate(html) {
    // 已完成的签到任务：任务名含“签到”，同一块内带“完成于 YYYY-MM-DD”
    var text = html.replace(/<[^>]+>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ');
    var m = text.match(/签到[^]{0,120}?完成于\s*(\d{4})-(\d{2})-(\d{2})/);
    if (m) return m[1] + '-' + m[2] + '-' + m[3];
    var m2 = text.match(/完成于\s*(\d{4})-(\d{2})-(\d{2})[^]{0,80}?签到/);
    if (m2) return m2[1] + '-' + m2[2] + '-' + m2[3];
    return '';
  }
  try {
    var doneResp = await get('https://www.52pojie.cn/home.php?mod=task&item=done');
    if (doneResp.http === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
    if (notLogged(doneResp.text)) { out.authExpired = true; return JSON.stringify(out); }
    var doneDate = findDoneDate(doneResp.text);
    out.doneDate = doneDate;
    out.done = !!doneDate;
    out.already = doneDate === today;
    if (out.already && MODE !== 'sign') {
      out.found = true;
      return JSON.stringify(out);
    }
    if (out.already && MODE === 'sign') {
      out.action = 'already';
      out.found = true;
      return JSON.stringify(out);
    }
    var taskResp = await get('https://www.52pojie.cn/home.php?mod=task');
    if (taskResp.http === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
    if (notLogged(taskResp.text)) { out.authExpired = true; return JSON.stringify(out); }
    var task = findSignTask(taskResp.text);
    if (task) { out.found = true; out.taskId = task.id; out.title = task.title; }
    if (MODE !== 'sign') return JSON.stringify(out);
    if (!task) {
      out.action = 'error';
      out.actionMsg = '未找到每日签到任务，论坛可能暂时暂停了签到任务';
      return JSON.stringify(out);
    }
    var applyResp = await get('https://www.52pojie.cn/home.php?mod=task&do=apply&id=' + encodeURIComponent(task.id));
    if (applyResp.http === -1) { out.error = '网络连接失败'; return JSON.stringify(out); }
    if (notLogged(applyResp.text)) { out.authExpired = true; return JSON.stringify(out); }
    var applyText = applyResp.text.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
    if (/不能再次申请/.test(applyText)) out.actionMsg = '不能再次申请';
    else if (/不是进行中的任务/.test(applyText)) out.actionMsg = '不是进行中的任务';
    // 无论申请响应如何，都核对已完成任务页（与原程序“核对签到结果”一致）
    var verify = await get('https://www.52pojie.cn/home.php?mod=task&item=done');
    var verifyDate = verify.http === 200 ? findDoneDate(verify.text) : '';
    if (verifyDate) out.doneDate = verifyDate;
    if (verifyDate === today) {
      out.action = 'ok';
      out.already = true;
      out.actionMsg = '每日签到红包任务已完成';
    } else {
      out.action = 'error';
      if (!out.actionMsg) out.actionMsg = '任务尚未完成，请稍后重试';
    }
  } catch (e) { out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}
