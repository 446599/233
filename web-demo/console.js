import { locale, t } from './i18n.js';
import { demoData } from './demo-data.js';
import { mountMaterial } from './material.js';
import { mountOverview, mountControl } from './control.js';
import { mountSettings, mountAceConfig } from './settings.js';
import { createPrintDetails } from './print-details.js';

const page = document.querySelector('#page');
const dialog = document.querySelector('#confirm');
const titles = {
  overview:t('总览', "Overview"), control:t('控制', "Control"), material:t('耗材', "Filament"), jobs:t('打印任务', "Jobs"), settings:t('设置', "Settings"),
  aceconfig:t('MultiACE 参数', "MultiACE configuration"), multiace:t('MultiACE 完整面板', "Full MultiACE panel"), printhub:t('上传与打印预检', "Upload and preflight"),
  devices:t('ACE 设备与固件', "ACE devices and firmware"), calibration:t('料管校准', "Tube calibration"), paxx:t('PAXX 维护与系统升级', "PAXX maintenance and updates"),
  screen:t('机身屏幕', "Printer screen"), fluidd:t('打印机工作台', "Printer workspace")
};
const parents = {aceconfig:'settings', devices:'settings', calibration:'settings', multiace:'material',
  printhub:'jobs', paxx:'settings', screen:'control', fluidd:'control'};
let selectedHead = 0;
let teardown = () => {};
let owner;
let noticeTimer;

function notice(message) {
  const box = document.querySelector('#notice');
  box.textContent = String(message);
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { box.textContent = ''; }, 6500);
}
function el(tag, attrs = {}, ...children) {
  const item = document.createElement(tag);
  for (const [key,value] of Object.entries(attrs)) {
    if (value === undefined || value === null) continue;
    if (key === 'class') item.className = value;
    else if (key.startsWith('on') && typeof value === 'function') item.addEventListener(key.slice(2),value);
    else if (key in item && !key.startsWith('aria-')) item[key] = value;
    else item.setAttribute(key, value);
  }
  item.append(...children);
  return item;
}
function errorText(data) {
  const detail = data?.detail ?? data?.error ?? data?.message;
  if (typeof detail === 'string') {
    if (detail.startsWith('{')) {
      try { return errorText(JSON.parse(detail)); } catch {}
    }
    return detail;
  }
  return detail?.message || '';
}
const readOnly = t('演示模式仅供浏览，此操作未发送到打印机。', "This is a read-only demo. The command was not sent to a printer.");
const screenImage = t('./media/screen.png', './media/screen-en.png');
const images = {
  '/screen/snapshot': screenImage,
  '/server/files/gcodes/thumbs/3DBenchy.png': './media/model.png',
  '/multiace/api/thumbnail': './media/model.png',
};

async function response(path, options = {}) {
  if ((options.method || 'GET') !== 'GET') throw new Error(readOnly);
  const route = path.split('?', 1)[0];
  if (Object.hasOwn(images, route)) {
    const etag = '"233-demo-image"';
    if (new Headers(options.headers).get('If-None-Match') === etag) {
      return new Response(null, {status:304});
    }
    const asset = await fetch(new URL(images[route], import.meta.url), {signal:options.signal});
    if (!asset.ok) throw new Error(t('演示图片加载失败', "Could not load the demo image."));
    return new Response(await asset.blob(), {headers:{'Content-Type':'image/png', ETag:etag}});
  }
  const data = demoData(path);
  if (data === undefined) throw new Error(t('演示中没有此项数据。', "This data is unavailable in the demo."));
  return Response.json(data);
}
async function api(path, options = {}) {
  const r = await response(path, options);
  const result = await r.json();
  if (result?.error) throw new Error(errorText(result) || t('操作失败', "Operation failed"));
  return result;
}
function confirmAction(text) {
  if (dialog.open) return Promise.resolve(false);
  if (!dialog.showModal) return Promise.resolve(window.confirm(text));
  dialog.returnValue = 'cancel';
  dialog.querySelector('p').textContent = text;
  return new Promise(resolve => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'ok'), {once:true});
    dialog.showModal();
  });
}
function tile(name, label) {
  return el('a',{class:'tile',href:'#' + name},el('strong',{},label),el('span',{'aria-hidden':'true'},'›'));
}
function errorBox(error, retry) {
  return el('div',{class:'error-box row',role:'status'},el('span',{},error.message || String(error)),
    el('button',{type:'button',onclick:retry},t('重试', "Retry")));
}
function integratedPanel(ctx, key) {
  ctx.root.replaceChildren(el('article', {class:'card stack'},
    el('h2', {}, titles[key]),
    el('p', {}, t('这项功能需要连接打印机。在线演示可以浏览耗材、打印任务和设置。', "This feature requires a connected printer. You can browse filament, print jobs, and settings in this demo."))));
}

async function mountJobs(ctx) {
  const wrap = el('section',{class:'stack'});
  const queue = el('div'), history = el('div');
  const details = createPrintDetails(ctx);
  ctx.root.replaceChildren(wrap);
  wrap.append(el('article',{class:'card stack'},el('h2',{},t('当前打印', "Current print")),details.root),
    el('div',{class:'links'},tile('printhub',t('上传 G-code 与打印预检', "Upload G-code and check the print")),tile('fluidd',t('文件管理', "File manager"))),
    el('article',{class:'card stack'},el('h2',{},t('待打印', "Queue")),queue),
    el('article',{class:'card stack'},el('h2',{},t('最近打印', "Print history")),history),
    el('button',{type:'button',onclick:refresh},t('刷新任务', "Refresh jobs")));
  let polling = false;
  async function refreshDetails() {
    if (polling || document.hidden) return;
    polling = true;
    try {
      await details.refresh();
    } catch {
      // The shared print panel handles unavailable status.
    } finally {
      polling = false;
    }
  }
  void refreshDetails();
  const timer = setInterval(refreshDetails, 4000);
  ctx.onCleanup(() => clearInterval(timer));
  let seq = 0, sending = false;
  async function refresh() {
    const revision = ++seq;
    await Promise.all([[queue,'/multiace/api/queue','queue'],[history,'/multiace/api/history?limit=12','jobs']].map(async ([section,path,field]) => {
      try {
        const data = await ctx.api(path);
        if (ctx.signal.aborted || revision !== seq) return;
        const rows = data[field];
        if (!Array.isArray(rows)) throw new Error(t('任务数据格式异常', "Invalid job data"));
        section.replaceChildren();
        if (!rows.length) section.append(el('p',{class:'muted'},field==='queue'?t('队列为空', "The queue is empty"):t('暂无打印记录', "No print history")));
        for (const row of rows) {
          const line = el('div',{class:'settings-row'},el('strong',{},row.filename || t('未命名文件', "Untitled file")));
          if (field === 'jobs') {
            const states = {completed:t('已完成', "Completed"),cancelled:t('已取消', "Canceled"),interrupted:t('已中断', "Interrupted"),error:t('失败', "Failed"),in_progress:t('打印中', "Printing"),standby:t('待机', "Idle")};
            line.append(el('span',{class:'muted'},states[row.status] || row.status || t('状态未知', "Unknown status")));
          } else {
            const ready = Array.isArray(row.changes) && !row.changes.length && typeof row.id === 'string';
            const b = el('button',{type:'button',disabled:!ready || sending},ready?t('开始打印', "Start print"):row.changes?.length?t('请重新匹配耗材', "Remap filament"):t('等待读取料槽', "Waiting for slot data"));
            b.onclick = async () => {
              if (sending || !(await ctx.confirm(t(`开始打印「${row.filename}」？`, `Start printing “${row.filename}”?`))) || ctx.signal.aborted) return;
              sending = true; b.disabled = true;
              try {
                const r = await ctx.api('/multiace/api/queue/' + encodeURIComponent(row.id) + '/launch',{method:'POST'});
                if (!r.ok) throw new Error(r.message || t('打印机未接受该任务', "The printer did not accept the job"));
                ctx.notice(t('打印机已接受任务', "Job accepted by the printer"));
              } catch(e) { ctx.notice(e.message); }
              finally { sending = false; if (!ctx.signal.aborted) refresh(); }
            };
            line.append(b);
          }
          section.append(line);
        }
      } catch(e) { if (!ctx.signal.aborted && revision === seq) section.replaceChildren(errorBox(e,refresh)); }
    }));
  }
  await refresh();
}

function mountScreen(ctx) {
  ctx.root.replaceChildren(el('article', {class:'card stack'},
    el('p', {class:'muted'}, t('233 Screen 模拟画面', "233 Screen preview")),
    el('img', {class:'demo-screen', src:screenImage, width:480, height:320,
      alt:t('233 Screen 打印进度示例', "Example print progress on 233 Screen")})));
}
const views = {overview:mountOverview,control:mountControl,material:mountMaterial,
  settings:mountSettings,aceconfig:mountAceConfig,jobs:mountJobs,screen:mountScreen};
function render() {
  const wanted = location.hash.slice(1);
  const key = Object.hasOwn(titles,wanted) ? wanted : 'overview';
  teardown();
  if (dialog.open) dialog.close('cancel');
  const abort = new AbortController(), cleanup = [];
  const slot = el('div');
  page.replaceChildren(slot);
  owner = slot;
  teardown = () => {
    abort.abort();
    for (const fn of cleanup.splice(0)) { try { fn(); } catch(e) { console.error(e); } }
  };
  document.title = titles[key] + t(' · 233 网页演示', " · 233 Web Demo");
  document.querySelector('#title').textContent=titles[key];
  const parent = document.querySelector('#parent');
  parent.hidden = !parents[key];
  if (!parent.hidden) { parent.href = '#'+parents[key]; parent.textContent='‹ '+titles[parents[key]]; }
  document.querySelector('#screen-link').hidden = key==='screen';
  document.querySelectorAll('#nav a').forEach(a=>{
    if (a.hash.slice(1)===(parents[key] || key)) a.setAttribute('aria-current','page'); else a.removeAttribute('aria-current');
  });
  const ctx = {root:slot, response, api, el, tile, errorBox, signal:abort.signal, notice,
    onCleanup:fn => cleanup.push(fn), open:name=>{if(Object.hasOwn(titles,name)) location.hash=name;},
    confirm:async msg=>owner===slot && !abort.signal.aborted && await confirmAction(msg) && !abort.signal.aborted,
    get head(){return selectedHead;},set head(value){if (Number.isInteger(value)&&value>=0&&value<4) selectedHead=value;}};
  Promise.resolve().then(()=>(views[key] || integratedPanel)(ctx,key)).catch(e=>{
    if (!abort.signal.aborted) slot.replaceChildren(errorBox(e,render));
  });
  window.scrollTo(0,0);
}
document.documentElement.lang = locale;
if (locale === 'en') {
  document.querySelectorAll('[data-en]').forEach(node => { node.textContent = node.dataset.en; });
  document.querySelector('#project-link').href = '../en.html#web-dashboard';
}
const navigation = document.querySelector('#nav');
navigation.setAttribute('aria-label', t('主导航', 'Main navigation'));
navigation.querySelectorAll('a').forEach(link => { link.textContent = titles[link.hash.slice(1)]; });
const switchLanguage = document.querySelector('#language-link');
function updateLanguageLink() {
  switchLanguage.href = t('?lang=en', '?lang=zh') + location.hash;
}
switchLanguage.textContent = t('English', '中文');
switchLanguage.lang = t('en', 'zh-CN');
switchLanguage.hreflang = switchLanguage.lang;
window.addEventListener('hashchange', () => {
  updateLanguageLink();
  render();
});
updateLanguageLink();
render();
