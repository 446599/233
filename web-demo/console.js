import { demoData } from './demo-data.js';
import { mountMaterial } from './material.js';
import { mountOverview, mountControl } from './control.js';
import { mountSettings, mountAceConfig } from './settings.js';
import { createPrintDetails } from './print-details.js';

const page = document.querySelector('#page');
const dialog = document.querySelector('#confirm');
const titles = {
  overview:'总览', control:'控制', material:'耗材', jobs:'打印任务', settings:'设置',
  aceconfig:'MultiACE 参数', multiace:'MultiACE 完整面板', printhub:'上传与打印预检',
  devices:'ACE 设备与固件', calibration:'料管校准', paxx:'PAXX 维护与系统升级',
  screen:'机身屏幕', fluidd:'打印机工作台'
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
const readOnly = '演示模式仅供浏览，此操作未发送到打印机。';
const images = {
  '/screen/snapshot': './media/screen.png',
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
    if (!asset.ok) throw new Error('演示图片加载失败');
    return new Response(await asset.blob(), {headers:{'Content-Type':'image/png', ETag:etag}});
  }
  const data = demoData(path);
  if (data === undefined) throw new Error('演示中没有此项数据。');
  return Response.json(data);
}
async function api(path, options = {}) {
  const r = await response(path, options);
  const result = await r.json();
  if (result?.error) throw new Error(errorText(result) || '操作失败');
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
    el('button',{type:'button',onclick:retry},'重试'));
}
function integratedPanel(ctx, key) {
  ctx.root.replaceChildren(el('article', {class:'card stack'},
    el('h2', {}, titles[key]),
    el('p', {}, '这项功能需要连接打印机。在线演示可以浏览耗材、打印任务和设置。')));
}

async function mountJobs(ctx) {
  const wrap = el('section',{class:'stack'});
  const queue = el('div'), history = el('div');
  const details = createPrintDetails(ctx);
  ctx.root.replaceChildren(wrap);
  wrap.append(el('article',{class:'card stack'},el('h2',{},'当前打印'),details.root),
    el('div',{class:'links'},tile('printhub','上传 G-code 与打印预检'),tile('fluidd','文件管理')),
    el('article',{class:'card stack'},el('h2',{},'待打印'),queue),
    el('article',{class:'card stack'},el('h2',{},'最近打印'),history),
    el('button',{type:'button',onclick:refresh},'刷新任务'));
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
        if (!Array.isArray(rows)) throw new Error('任务数据格式异常');
        section.replaceChildren();
        if (!rows.length) section.append(el('p',{class:'muted'},field==='queue'?'队列为空':'暂无打印记录'));
        for (const row of rows) {
          const line = el('div',{class:'settings-row'},el('strong',{},row.filename || '未命名文件'));
          if (field === 'jobs') {
            const states = {completed:'已完成',cancelled:'已取消',interrupted:'已中断',error:'失败',in_progress:'打印中',standby:'待机'};
            line.append(el('span',{class:'muted'},states[row.status] || row.status || '状态未知'));
          } else {
            const ready = Array.isArray(row.changes) && !row.changes.length && typeof row.id === 'string';
            const b = el('button',{type:'button',disabled:!ready || sending},ready?'开始打印':row.changes?.length?'请重新匹配耗材':'等待读取料槽');
            b.onclick = async () => {
              if (sending || !(await ctx.confirm('开始打印「' + row.filename + '」？')) || ctx.signal.aborted) return;
              sending = true; b.disabled = true;
              try {
                const r = await ctx.api('/multiace/api/queue/' + encodeURIComponent(row.id) + '/launch',{method:'POST'});
                if (!r.ok) throw new Error(r.message || '打印机未接受该任务');
                ctx.notice('打印机已接受任务');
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
    el('p', {class:'muted'}, '233 Screen 模拟画面'),
    el('img', {class:'demo-screen', src:'./media/screen.png', width:480, height:320,
      alt:'233 Screen 打印进度示例'})));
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
  document.title = titles[key] + ' · 233 网页演示';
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
if (new URLSearchParams(location.search).get('from') === 'en') {
  document.querySelector('#project-link').href = '../en.html#web-dashboard';
}
window.addEventListener('hashchange',render);
render();
