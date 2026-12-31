// 重建模板（非原程序内嵌）：2345 每日签到（jifen.2345.com）
// 原程序走 api.yl234.com/pcnew/pc/public 接口；由于接口参数未知，
// 这里采用页面 DOM 读取 + 点击签到按钮 + 结果复核的方式，MODE: query / sign
async function(){
  var MODE = '__MODE__';
  var out = { authExpired: false, error: '', checked: false, streak: 0, action: 'none', actionMsg: '', pageText: '' };
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function pageText() {
    return (document.body ? (document.body.innerText || '') : '').replace(/\r/g, '');
  }
  function detect(text) {
    var checked = /今日已签到|已签到|已领取/.test(text) && !/未签到|今日未签到/.test(text);
    var m = text.match(/连续签到\s*(\d+)\s*天/);
    out.streak = m ? parseInt(m[1], 10) : 0;
    out.checked = checked;
    return checked;
  }
  function findSignEl() {
    var els = document.querySelectorAll('a,button,div,span,li,p,img');
    var best = null;
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var t = (el.innerText || el.textContent || '').replace(/\s+/g, '').trim();
      if (!t || t.length > 10) continue;
      if (/^(立即签到|点击签到|每日签到|签到)$/.test(t)) {
        var r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          if (/^(立即签到|点击签到)$/.test(t)) return el;
          if (!best) best = el;
        }
      }
    }
    return best;
  }
  function findConfirmEl() {
    var els = document.querySelectorAll('a,button,span,div');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var t = (el.innerText || '').replace(/\s+/g, '').trim();
      if (/^(确定|确认|立即领取|知道了)$/.test(t)) {
        var r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) return el;
      }
    }
    return null;
  }
  try {
    var text = pageText();
    if (/请先登录|立即登录|登录后/.test(text) && !/退出登录/.test(text)) {
      // 页面可能尚未加载完登录态，稍等再看一次
      await sleep(1200);
      text = pageText();
    }
    if (/请先登录|立即登录/.test(text) && !/退出登录/.test(text)) {
      out.authExpired = true;
      return JSON.stringify(out);
    }
    detect(text);
    if (MODE !== 'sign') {
      return JSON.stringify(out);
    }
    if (out.checked) {
      out.action = 'already';
      return JSON.stringify(out);
    }
    var el = findSignEl();
    if (!el) {
      out.action = 'error';
      out.actionMsg = '未找到签到按钮，页面可能已改版，请手动打开 jifen.2345.com 签到';
      return JSON.stringify(out);
    }
    el.click();
    await sleep(1500);
    var confirm = findConfirmEl();
    if (confirm) { confirm.click(); await sleep(1800); }
    text = pageText();
    detect(text);
    if (/签到成功|成功获得|获得\s*5\s*经验|经验\s*\+\s*5/.test(text) || out.checked) {
      out.action = 'ok';
      out.actionMsg = '签到成功，获得 5 经验';
    } else {
      out.action = 'error';
      out.actionMsg = '已点击签到，但未能确认结果，请稍后查询';
    }
  } catch (e) { out.error = String(e && e.message ? e.message : e); }
  return JSON.stringify(out);
}
