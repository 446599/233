import {
  PAXX_SETTINGS_URL, SYSTEM_OVERVIEW_URL, SYSTEM_ACTIONS_URL,
  FIRMWARE_FILES_URL, FIRMWARE_STATUS_URL,
  renderPaxxGroupCard, renderSystemOverviewSection, renderLocalUpgradeCard, renderDangerZoneCard,
} from './settings-system.js';
import {
  MULTIACE_CATALOG_URL, MULTIACE_CONFIG_URL,
  renderMultiAceGroupCard, renderHeadWiringCard, renderBgSwapCard, renderTipformCard,
  renderPerAceDryerCard, renderSpoolmanCard, renderOrcaSnapshotsCard,
  renderMediaExtrasCard, renderNotifyCard, renderDebugRawConfigCard,
} from './settings-multiace.js';
import { ACEFW_CATALOG_URL, renderAceFwSection } from './settings-acefw.js';

const SECTIONS = [
  {id: 'overview', label: '系统概览与维护'},
  {id: 'printing', label: '打印、运动与调平'},
  {id: 'multiace', label: '多色与进退料'},
  {id: 'dryer_ace', label: '烘干与 ACE 硬件'},
  {id: 'spools', label: '耗材库、RFID 与切片'},
  {id: 'media_ui', label: '摄像、屏幕与外设'},
  {id: 'network', label: '网络、安全与通知'},
  {id: 'system_danger', label: '固件更新、诊断与危险区'},
];

const PAXX_GROUP_SECTION = {
  printing: 'printing',
  motion: 'printing',
  materials: 'spools',
  camera: 'media_ui',
  interface: 'media_ui',
  remote: 'network',
  updates: 'system_danger',
  maintenance: 'system_danger',
};

const MODE_WIRING_UI_KEYS = new Set(['language', 'display_index_base', 'macro_layout_enabled']);
const PREFLIGHT_KEYS = new Set(['preflight_max_copies', 'preflight_copies_strict']);

function externalPill(el, href, label) {
  return el('a', {class: 'u1-pill-link', href, target: '_blank', rel: 'noopener'}, label);
}

function renderNativeLinksCard(ctx) {
  const {el} = ctx;
  return el('article', {class: 'card stack settings-card'},
    el('h2', {}, '三个原生配置页完整入口'),
    el('p', {class: 'muted'}, '所有原生配置页均完整保留，可直接在控制台内嵌打开或新窗口访问。'),
    el('div', {class: 'u1-native-grid'},
      el('div', {class: 'u1-subpanel stack'},
        el('strong', {}, 'PAXX 原生固件配置'),
        el('p', {class: 'muted'}, '访问原版 PAXX 扩展设置、状态与恢复操作页面。'),
        el('div', {class: 'row'},
          el('a', {class: 'u1-pill-link', href: '#paxx'}, '应用内打开'),
          externalPill(el, '/firmware-config/', '新窗口 /firmware-config/ ↗'))),
      el('div', {class: 'u1-subpanel stack'},
        el('strong', {}, 'MultiACE 原生网页面板'),
        el('p', {class: 'muted'}, '访问完整 MultiACE 控制台、料槽总览与参数编辑器。'),
        el('div', {class: 'row'},
          el('a', {class: 'u1-pill-link', href: '#multiace'}, '应用内打开'),
          el('a', {class: 'u1-pill-link', href: '#aceconfig'}, '打开 MultiACE 参数编辑器'),
          externalPill(el, '/multiace/', '新窗口 /multiace/ ↗'))),
      el('div', {class: 'u1-subpanel stack'},
        el('strong', {}, 'Fluidd / Mainsail 原生工作台'),
        el('p', {class: 'muted'}, '访问完整 Klipper 控制台、配置文件管理器与控制台终端。'),
        el('div', {class: 'row'},
          el('a', {class: 'u1-pill-link', href: '#fluidd'}, '应用内打开'),
          externalPill(el, '/?workspace=1', '新窗口 /?workspace=1 ↗')))));
}

function renderPreflightPrefsCard(ctx) {
  const {el} = ctx;
  const bedMesh = el('input', {type: 'checkbox'});
  const camera = el('input', {type: 'checkbox'});
  const flowCal = el('input', {type: 'checkbox'});
  const sendBtn = el('button', {type: 'button'}, '下发本次打印偏好');
  sendBtn.onclick = async () => {
    if (!(await ctx.confirm('立即向 Klipper 下发所选打印前偏好？'))) return;
    sendBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/preflight/prefs', {
        method: 'POST',
        body: {bed_mesh: bedMesh.checked, camera: camera.checked, flow_cal: flowCal.checked},
      });
      ctx.notice(r.sent ? '已发送打印偏好到 Klipper' : '未勾选任何偏好项，未发送指令');
    } catch (e) { ctx.notice(e.message); }
    finally { sendBtn.disabled = false; }
  };
  return el('article', {class: 'card stack settings-card'},
    el('h2', {}, '打印前临时偏好（Klipper Preflight）'),
    el('p', {class: 'muted'}, '下发到当前打印队列的即时偏好开关（不影响 PAXX 全局默认设置）。'),
    el('div', {class: 'row'},
      el('label', {class: 'u1-check-chip'}, bedMesh, el('span', {}, '强制床网调平')),
      el('label', {class: 'u1-check-chip'}, camera, el('span', {}, '启用录像')),
      el('label', {class: 'u1-check-chip'}, flowCal, el('span', {}, '流量校准'))),
    el('div', {class: 'row'}, sendBtn));
}

export function mountSettings(ctx) {
  const {el, tile} = ctx;
  const state = {
    activeTab: 'overview',
    paxxSchema: null,
    paxxLoading: true,
    paxxError: null,
    systemOverview: null,
    systemOverviewNote: '',
    systemActions: null,
    systemActionsNote: '',
    firmwareFiles: null,
    firmwareStatus: null,
    firmwareNote: '',
    multiaceCatalog: null,
    multiaceNote: '',
    acefwCatalog: null,
    acefwNote: '',
    pendingKlipperRestart: false,
    busy: false,
  };
  const expanded = new Set();

  const search = el('input', {
    type: 'search',
    placeholder: '查找全部设置，例如：调平、烘干、空槽旋转、冲刷、RFID、SSH、ACE 固件',
    'aria-label': '查找设置',
  });

  const restartBtn = el('button', {type: 'button', class: 'primary'}, '重启 Klipper 使修改生效');
  const restartBanner = el('div', {class: 'u1-restart-banner row u1-between', hidden: true},
    el('strong', {}, '存在已写入 ace.cfg 的静态参数修改，需重启 Klipper 生效。'),
    restartBtn);

  restartBtn.onclick = async () => {
    if (!(await ctx.confirm('确认立即触发 Klipper 固件重启（FIRMWARE_RESTART）？请确保当前没有正在运行的打印任务。'))) return;
    restartBtn.disabled = true;
    try {
      await ctx.api('/printer/firmware_restart', {method: 'POST', body: {}});
      state.pendingKlipperRestart = false;
      updateRestartBanner();
      ctx.notice('已发送 Klipper 重启指令，连接将在数秒内恢复');
    } catch (e) {
      ctx.notice('重启请求失败：' + e.message);
    } finally {
      restartBtn.disabled = false;
    }
  };

  function updateRestartBanner() {
    restartBanner.hidden = !state.pendingKlipperRestart;
  }

  const quickBar = el('div', {class: 'card u1-quickbar stack'},
    el('div', {class: 'row u1-between'},
      el('strong', {}, '原生配置页入口'),
      el('small', {class: 'muted'}, '所有原厂 / PAXX / MultiACE / Fluidd 页面完整保留')),
    el('div', {class: 'u1-quicklinks'},
      tile('aceconfig', 'MultiACE 参数'),
      el('div', {class: 'u1-quickgroup'},
        el('a', {class: 'u1-pill-link', href: '#paxx'}, 'PAXX 原生设置'),
        externalPill(el, '/firmware-config/', '新窗 ↗')),
      el('div', {class: 'u1-quickgroup'},
        el('a', {class: 'u1-pill-link', href: '#multiace'}, 'MultiACE 原生面板'),
        externalPill(el, '/multiace/', '新窗 ↗')),
      el('div', {class: 'u1-quickgroup'},
        el('a', {class: 'u1-pill-link', href: '#fluidd'}, 'Fluidd/Mainsail 工作台'),
        externalPill(el, '/?workspace=1', '新窗 ↗'))));

  const subNav = el('nav', {class: 'u1-settings-nav', 'aria-label': '设置分类'});
  const mainPane = el('div', {class: 'stack u1-settings-main'});
  const shell = el('div', {class: 'u1-settings-shell'}, subNav, mainPane);
  const rootWrap = el('section', {class: 'stack u1-settings-root'},
    el('article', {class: 'card stack'},
      el('div', {class: 'row u1-between'},
        el('h2', {}, '统一设置中心'),
        el('small', {class: 'muted'}, 'PAXX 系统设置 · MultiACE 参数 · ACE2K 固件 · 维护与升级')),
      search),
    restartBanner,
    quickBar,
    shell);
  ctx.root.replaceChildren(rootWrap);

  function renderSubNav(query) {
    subNav.replaceChildren(...SECTIONS.map(sec => {
      const btn = el('button', {
        type: 'button',
        class: 'u1-subnav-btn',
        'aria-current': !query && state.activeTab === sec.id ? 'true' : 'false',
      }, sec.label);
      btn.onclick = () => {
        if (search.value.trim()) search.value = '';
        state.activeTab = sec.id;
        draw();
      };
      return btn;
    }));
  }

  function paxxCardsForSection(sectionId, query = '') {
    if (!state.paxxSchema) return [];
    const out = [];
    for (const group of state.paxxSchema.groups || []) {
      const mapped = PAXX_GROUP_SECTION[group.id] || 'overview';
      if (!query && mapped !== sectionId) continue;
      const items = (state.paxxSchema.settings || []).filter(item =>
        !item.hidden && item.group === group.id && (!query ||
          [group.label, item.label, item.id, item.source_label, item.description].join(' ').toLowerCase().includes(query)));
      if (!items.length) continue;
      out.push(renderPaxxGroupCard(ctx, group, items, {
        expanded,
        query,
        defaultOpen: !query && sectionId === 'overview',
        onBusyChange: b => { state.busy = b; mainPane.inert = b; },
        onReload: reloadPaxx,
      }));
    }
    return out;
  }

  function multiaceGroupById(id) {
    return (state.multiaceCatalog?.groups || []).find(g => g.id === id);
  }

  function renderMultiAceNoticeIfMissing() {
    if (state.multiaceCatalog || !state.multiaceNote) return null;
    return el('article', {class: 'card stack settings-card'},
      el('h2', {}, 'MultiACE 结构化参数'),
      el('p', {class: 'muted u1-soft-note'}, state.multiaceNote));
  }

  function renderSearchResults(query) {
    const nodes = [];
    if (state.paxxError) nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
    nodes.push(...paxxCardsForSection(null, query));

    if (state.multiaceCatalog) {
      for (const g of state.multiaceCatalog.groups || []) {
        const matched = (g.items || []).filter(item =>
          [g.title, g.description, item.key, item.label, item.description].join(' ').toLowerCase().includes(query));
        if (matched.length) {
          nodes.push(renderMultiAceGroupCard(ctx, `MultiACE · ${g.title}`, g.description, matched, state, helpers, {showAll: true}));
        }
      }
    }

    const aceKeywords = ['ace', 'ace2k', '固件', '烧写', '-r2', '-jr2', 'r2', 'jr2', '空槽', '旋转', '烘干'];
    if (state.acefwCatalog && aceKeywords.some(k => query.includes(k) || k.includes(query))) {
      nodes.push(...renderAceFwSection(ctx, state, helpers));
    }
    const sysKeywords = ['ssh', 'klipper', 'moonraker', 'u1', '升级', '固件', '日志', 'tailscale', '重启'];
    if (sysKeywords.some(k => query.includes(k))) {
      nodes.push(...renderSystemOverviewSection(ctx, state));
    }

    if (!nodes.length) {
      nodes.push(el('p', {class: 'empty'}, '未找到匹配的设备设置'));
    }
    mainPane.replaceChildren(...nodes.filter(Boolean));
  }

  function renderActiveTab() {
    const nodes = [];
    const tab = state.activeTab;

    if (tab === 'overview') {
      if (state.paxxLoading && !state.paxxSchema && !state.paxxError) {
        nodes.push(el('p', {class: 'muted'}, '正在读取设备设置…'));
      } else if (state.paxxError) {
        nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
      } else {
        nodes.push(...paxxCardsForSection('overview'));
      }
      nodes.push(...renderSystemOverviewSection(ctx, state));
    } else if (tab === 'printing') {
      if (state.paxxError) nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
      nodes.push(...paxxCardsForSection('printing'));
      const sr = multiaceGroupById('spools_rfid');
      if (sr) {
        const pfItems = (sr.items || []).filter(i => PREFLIGHT_KEYS.has(i.key));
        if (pfItems.length) {
          nodes.push(renderMultiAceGroupCard(ctx, '预检同色副本策略', 'MultiACE 打印预检对多色同色料盘的分配规则。', pfItems, state, helpers));
        }
      } else {
        nodes.push(renderMultiAceNoticeIfMissing());
      }
      nodes.push(renderPreflightPrefsCard(ctx));
    } else if (tab === 'multiace') {
      if (!state.multiaceCatalog) {
        nodes.push(renderMultiAceNoticeIfMissing() || el('p', {class: 'muted'}, '正在读取 MultiACE 参数…'));
      } else {
        nodes.push(renderHeadWiringCard(ctx, state, helpers));
        const mw = multiaceGroupById('mode_wiring');
        if (mw) {
          const coreItems = (mw.items || []).filter(i => !MODE_WIRING_UI_KEYS.has(i.key));
          nodes.push(renderMultiAceGroupCard(ctx, '多色运行模式与硬件驱动', mw.description, coreItems, state, helpers));
        }
        const fs = multiaceGroupById('feed_safety');
        if (fs) nodes.push(renderMultiAceGroupCard(ctx, fs.title, fs.description, fs.items, state, helpers));
        const ps = multiaceGroupById('purge_swap');
        if (ps) nodes.push(renderMultiAceGroupCard(ctx, ps.title, ps.description, ps.items, state, helpers));
        const bg = multiaceGroupById('bg_swap');
        nodes.push(renderBgSwapCard(ctx, state, helpers, bg?.items || []));
        nodes.push(renderTipformCard(ctx, state, helpers));
      }
    } else if (tab === 'dryer_ace') {
      const dr = multiaceGroupById('dryer');
      if (dr) nodes.push(renderMultiAceGroupCard(ctx, dr.title, dr.description, dr.items, state, helpers));
      else if (!state.multiaceCatalog) nodes.push(renderMultiAceNoticeIfMissing());
      if (state.multiaceCatalog) nodes.push(renderPerAceDryerCard(ctx, state, helpers));
      nodes.push(...renderAceFwSection(ctx, state, helpers));
    } else if (tab === 'spools') {
      if (state.paxxError) nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
      nodes.push(...paxxCardsForSection('spools'));
      const sr = multiaceGroupById('spools_rfid');
      if (sr) {
        const spoolItems = (sr.items || []).filter(i => !PREFLIGHT_KEYS.has(i.key));
        nodes.push(renderMultiAceGroupCard(ctx, '耗材库、PA 同步与 RFID', sr.description, spoolItems, state, helpers));
      } else {
        nodes.push(renderMultiAceNoticeIfMissing());
      }
      if (state.multiaceCatalog) {
        nodes.push(renderSpoolmanCard(ctx, state, helpers));
        nodes.push(renderOrcaSnapshotsCard(ctx, state, helpers));
      }
    } else if (tab === 'media_ui') {
      if (state.paxxError) nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
      nodes.push(...paxxCardsForSection('media_ui'));
      const mw = multiaceGroupById('mode_wiring');
      if (mw) {
        const uiItems = (mw.items || []).filter(i => MODE_WIRING_UI_KEYS.has(i.key));
        if (uiItems.length) {
          nodes.push(renderMultiAceGroupCard(ctx, 'MultiACE 界面与编号偏好', '控制台语言、通道起始编号与宏布局。', uiItems, state, helpers));
        }
      }
      nodes.push(renderMediaExtrasCard(ctx, state));
    } else if (tab === 'network') {
      if (state.paxxError) nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
      nodes.push(...paxxCardsForSection('network'));
      if (state.multiaceCatalog) nodes.push(renderNotifyCard(ctx, state, helpers));
      else nodes.push(renderMultiAceNoticeIfMissing());
    } else if (tab === 'system_danger') {
      nodes.push(renderLocalUpgradeCard(ctx, state, helpers));
      if (state.paxxError) nodes.push(ctx.errorBox(state.paxxError, reloadPaxx));
      nodes.push(...paxxCardsForSection('system_danger'));
      const dg = multiaceGroupById('diagnostics');
      if (dg) nodes.push(renderMultiAceGroupCard(ctx, dg.title, dg.description, dg.items, state, helpers));
      nodes.push(...renderDebugRawConfigCard(ctx, state, helpers));
      nodes.push(renderDangerZoneCard(ctx, state));
      nodes.push(renderNativeLinksCard(ctx));
    }

    mainPane.replaceChildren(...nodes.filter(Boolean));
  }

  function draw() {
    if (ctx.signal.aborted) return;
    const query = search.value.trim().toLowerCase();
    renderSubNav(query);
    if (query) renderSearchResults(query);
    else renderActiveTab();
  }

  search.oninput = () => {
    if (!state.busy) draw();
  };

  async function reloadPaxx() {
    state.paxxLoading = true;
    try {
      const result = await ctx.api(PAXX_SETTINGS_URL, {signal: ctx.signal});
      if (!result.available || !Array.isArray(result.settings) || !Array.isArray(result.groups)) {
        throw new Error('打印机没有返回可用设置');
      }
      if (ctx.signal.aborted) return;
      state.paxxSchema = result;
      state.paxxError = null;
    } catch (e) {
      if (!ctx.signal.aborted) {
        state.paxxError = e;
      }
    } finally {
      state.paxxLoading = false;
      if (!ctx.signal.aborted) draw();
    }
  }

  async function reloadMultiAce() {
    try {
      const res = await ctx.api(MULTIACE_CATALOG_URL, {signal: ctx.signal});
      if (ctx.signal.aborted) return;
      state.multiaceCatalog = res;
      state.multiaceNote = '';
    } catch (e) {
      if (!ctx.signal.aborted) {
        state.multiaceNote = 'MultiACE 参数接口未连接：' + e.message;
      }
    }
    if (!ctx.signal.aborted) draw();
  }

  async function reloadAceFw() {
    try {
      const res = await ctx.api(ACEFW_CATALOG_URL, {signal: ctx.signal});
      if (ctx.signal.aborted) return;
      state.acefwCatalog = res;
      state.acefwNote = '';
    } catch (e) {
      if (!ctx.signal.aborted) {
        state.acefwNote = 'ACE 固件服务未连接：' + e.message;
      }
    }
    if (!ctx.signal.aborted) draw();
  }

  async function reloadSystem() {
    const [ov, act, files, fst] = await Promise.allSettled([
      ctx.api(SYSTEM_OVERVIEW_URL, {signal: ctx.signal}),
      ctx.api(SYSTEM_ACTIONS_URL, {signal: ctx.signal}),
      ctx.api(FIRMWARE_FILES_URL, {signal: ctx.signal}),
      ctx.api(FIRMWARE_STATUS_URL, {signal: ctx.signal}),
    ]);
    if (ctx.signal.aborted) return;
    if (ov.status === 'fulfilled') { state.systemOverview = ov.value; state.systemOverviewNote = ''; }
    else { state.systemOverviewNote = '系统概览服务未连接：' + ov.reason.message; }
    if (act.status === 'fulfilled') { state.systemActions = act.value; state.systemActionsNote = ''; }
    else { state.systemActionsNote = '系统动作服务未连接：' + act.reason.message; }
    if (files.status === 'fulfilled') state.firmwareFiles = files.value;
    if (fst.status === 'fulfilled') state.firmwareStatus = fst.value;
    if (files.status === 'rejected' && fst.status === 'rejected') {
      state.firmwareNote = '本地固件升级服务未连接：' + files.reason.message;
    }
    draw();
  }

  async function reloadFirmwareFiles() {
    try {
      const [files, fst] = await Promise.all([
        ctx.api(FIRMWARE_FILES_URL, {signal: ctx.signal}),
        ctx.api(FIRMWARE_STATUS_URL, {signal: ctx.signal}),
      ]);
      if (ctx.signal.aborted) return;
      state.firmwareFiles = files;
      state.firmwareStatus = fst;
      draw();
    } catch (e) {
      if (!ctx.signal.aborted) ctx.notice(e.message);
    }
  }

  const helpers = {
    reloadPaxx,
    reloadMultiAce,
    reloadAceFw,
    reloadFirmwareFiles,
    updateRestartBanner,
  };

  draw();
  void Promise.allSettled([reloadPaxx(), reloadSystem(), reloadMultiAce(), reloadAceFw()]);
}

const PARAMS = {
  feed_speed:'进料速度（mm/s）',retract_speed:'回抽速度（mm/s）',load_length:'进料长度（mm）',
  retract_length:'完整退料长度（mm）',swap_retract_length:'换料回抽长度（mm）',load_retry:'进料重试次数',
  unload_retry:'退料重试次数',extrusion_retry:'挤出重试次数',dryer_temp:'烘干温度（°C）',dryer_duration:'烘干时长（分钟）'
};
function scalarLines(text) {
  const lines=text.split('\n');
  let section='';
  const fields = [];
  for (const [n,line] of lines.entries()) {
    const header=line.match(/^\s*\[([^\]]+)\]/);
    if (header) {section=header[1].trim();continue;}
    if (section!=='ace') continue;
    const m=line.match(/^(\s*([a-z_]+)\s*[:=]\s*)([-+]?(?:\d*\.\d+|\d+))([ \t]*(?:[#;].*)?\r?)$/i);
    if (m && Object.hasOwn(PARAMS,m[2])) fields.push({n,key:m[2],value:m[3],prefix:m[1],suffix:m[4]});
  }
  return fields;
}
export function mountAceConfig(ctx) {
  const {el,tile} = ctx;
  const content=el('div',{class:'stack'}), raw=el('textarea',{rows:18,spellcheck:false,'aria-label':'ace.cfg 完整配置'});
  const form=el('div',{class:'grid'}), save=el('button',{class:'primary',type:'button',disabled:true},'保存配置');
  const rawPanel=el('details',{class:'panel'},el('summary',{},'完整 ace.cfg'),raw);
  const msg=el('p',{role:'status',class:'muted'});
  const refresh=el('button',{type:'button'},'重新读取');
  ctx.root.replaceChildren(el('section',{class:'stack'},el('div',{class:'links'},tile('devices','设备、驱动与固件'),tile('calibration','料管校准')),content));
  let revision='',base='',writing=false;
  function dirty(){save.disabled=writing || !revision || raw.value===base || !raw.value.trim();}
  function renderFields() {
    form.replaceChildren();
    for(const entry of scalarLines(raw.value)) {
      const input=el('input',{type:'number',step:'any',value:entry.value});
      input.oninput=()=>{
        const lines=raw.value.split('\n');
        lines[entry.n]=entry.prefix+input.value+entry.suffix; raw.value=lines.join('\n');
        input.setCustomValidity(input.value.trim() ? '':'请输入数值');dirty();
      };
      form.append(el('label',{class:'settings-fields'},PARAMS[entry.key],input));
    }
  }
  async function load() {
    refresh.disabled=true;save.disabled=true;
    try {
      const data=await ctx.api(MULTIACE_CONFIG_URL,{signal:ctx.signal});
      if (ctx.signal.aborted) return;
      if(typeof data.content!=='string' || !data.sha1) throw new Error('当前服务未提供配置版本，无法核对并发修改');
      // TEXTAREA normalizes CRLF. Remember the on-disk convention when saving.
      revision=data.sha1; base=data.content.replace(/\r\n/g,'\n');
      raw.dataset.crlf=String(data.content.includes('\r\n')); raw.value=base;
      renderFields();dirty();
      content.replaceChildren(el('article',{class:'card stack'},el('h2',{},'送料与烘干默认值'),form),rawPanel,el('div',{class:'row'},save,refresh),msg);
    } catch(e) {
      if(!ctx.signal.aborted) {
        msg.textContent=e.message;
        if(!revision) content.replaceChildren(ctx.errorBox(e,load));
      }
    } finally {refresh.disabled=false;dirty();}
  }
  raw.oninput=()=>{renderFields();dirty();};
  refresh.onclick=async()=>{if (raw.value!==base && !await ctx.confirm('放弃未保存的修改并重新读取？')) return; await load();};
  save.onclick=async()=>{
    if (writing || save.disabled) return;
    for (const input of form.querySelectorAll('input')) if (!input.reportValidity()) return;
    if (!await ctx.confirm('保存当前 ace.cfg？更改会写入打印机，部分参数在重启后生效。')) return;
    const value=raw.value;
    const disk=raw.dataset.crlf==='true' ? value.replace(/\n/g,'\r\n') : value;
    writing=true;content.inert=true;dirty();
    try {
      const r=await ctx.api(MULTIACE_CONFIG_URL,{method:'PUT',body:{content:disk,base_sha1:revision,restart_klipper:false}});
      const check=await ctx.api(MULTIACE_CONFIG_URL);
      if (!r.sha1 || r.sha1!==check.sha1 || check.content!==disk) throw new Error('未能从设备读回相同的配置，请重新读取');
      revision=check.sha1;base=value;msg.textContent='配置已保存并读回确认。';
    } catch(e) {
      msg.textContent=e.status===409?'设备上的配置已被修改。请保留所需改动，重新读取后再保存。':'保存结果未确认：'+e.message;
    } finally {writing=false;content.inert=false;dirty();}
  };
  load();
}
