import { t } from './i18n.js';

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
  {id: 'overview', label: t('系统概览与维护', 'System overview and maintenance')},
  {id: 'printing', label: t('打印、运动与调平', 'Printing, motion and leveling')},
  {id: 'multiace', label: t('多色与进退料', 'Multi-material, loading and unloading')},
  {id: 'dryer_ace', label: t('烘干与 ACE 硬件', 'Drying and ACE hardware')},
  {id: 'spools', label: t('耗材库、RFID 与切片', 'Spool library, RFID and slicer')},
  {id: 'media_ui', label: t('摄像、屏幕与外设', 'Camera, screen and peripherals')},
  {id: 'network', label: t('网络、安全与通知', 'Network, security and notifications')},
  {id: 'system_danger', label: t('固件更新、诊断与危险区', 'Firmware updates, diagnostics and advanced actions')},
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
    el('h2', {}, t('三个原生配置页完整入口', 'Original settings pages')),
    el('p', {class: 'muted'}, t('所有原生配置页均完整保留，可直接在控制台内嵌打开或新窗口访问。', 'Open the original settings pages inside the console or in a new window.')),
    el('div', {class: 'u1-native-grid'},
      el('div', {class: 'u1-subpanel stack'},
        el('strong', {}, t('PAXX 原生固件配置', 'PAXX firmware settings')),
        el('p', {class: 'muted'}, t('访问原版 PAXX 扩展设置、状态与恢复操作页面。', 'Open the original PAXX settings, status and recovery tools.')),
        el('div', {class: 'row'},
          el('a', {class: 'u1-pill-link', href: '#paxx'}, t('应用内打开', 'Open in the console')),
          externalPill(el, '/firmware-config/', t('新窗口 /firmware-config/ ↗', 'New window /firmware-config/ ↗')))),
      el('div', {class: 'u1-subpanel stack'},
        el('strong', {}, t('MultiACE 原生网页面板', 'MultiACE web panel')),
        el('p', {class: 'muted'}, t('访问完整 MultiACE 控制台、料槽总览与参数编辑器。', 'Open the MultiACE console, slot overview and settings editor.')),
        el('div', {class: 'row'},
          el('a', {class: 'u1-pill-link', href: '#multiace'}, t('应用内打开', 'Open in the console')),
          el('a', {class: 'u1-pill-link', href: '#aceconfig'}, t('打开 MultiACE 参数编辑器', 'Open the MultiACE settings editor')),
          externalPill(el, '/multiace/', t('新窗口 /multiace/ ↗', 'New window /multiace/ ↗')))),
      el('div', {class: 'u1-subpanel stack'},
        el('strong', {}, t('Fluidd / Mainsail 原生工作台', 'Fluidd / Mainsail workspace')),
        el('p', {class: 'muted'}, t('访问完整 Klipper 控制台、配置文件管理器与控制台终端。', 'Open the full Klipper dashboard, configuration files and terminal.')),
        el('div', {class: 'row'},
          el('a', {class: 'u1-pill-link', href: '#fluidd'}, t('应用内打开', 'Open in the console')),
          externalPill(el, '/?workspace=1', t('新窗口 /?workspace=1 ↗', 'New window /?workspace=1 ↗'))))));
}

function renderPreflightPrefsCard(ctx) {
  const {el} = ctx;
  const bedMesh = el('input', {type: 'checkbox'});
  const camera = el('input', {type: 'checkbox'});
  const flowCal = el('input', {type: 'checkbox'});
  const sendBtn = el('button', {type: 'button'}, t('下发本次打印偏好', 'Send print preferences'));
  sendBtn.onclick = async () => {
    if (!(await ctx.confirm(t('立即向 Klipper 下发所选打印前偏好？', 'Send the selected preflight preferences to Klipper now?')))) return;
    sendBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/preflight/prefs', {
        method: 'POST',
        body: {bed_mesh: bedMesh.checked, camera: camera.checked, flow_cal: flowCal.checked},
      });
      ctx.notice(r.sent ? t('已发送打印偏好到 Klipper', 'Sent print preferences to Klipper') : t('未勾选任何偏好项，未发送指令', 'No preferences selected. No command sent.'));
    } catch (e) { ctx.notice(e.message); }
    finally { sendBtn.disabled = false; }
  };
  return el('article', {class: 'card stack settings-card'},
    el('h2', {}, t('打印前临时偏好（Klipper Preflight）', 'Klipper preflight preferences for this print')),
    el('p', {class: 'muted'}, t(
      '下发到当前打印队列的即时偏好开关（不影响 PAXX 全局默认设置）。',
      'Apply preferences to the current print queue. The global PAXX defaults still apply to future jobs.',
    )),
    el('div', {class: 'row'},
      el('label', {class: 'u1-check-chip'}, bedMesh, el('span', {}, t('强制床网调平', 'Force bed mesh leveling'))),
      el('label', {class: 'u1-check-chip'}, camera, el('span', {}, t('启用录像', 'Enable recording'))),
      el('label', {class: 'u1-check-chip'}, flowCal, el('span', {}, t('流量校准', 'Flow calibration')))),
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
    placeholder: t(
      '查找全部设置，例如：调平、烘干、空槽旋转、冲刷、RFID、SSH、ACE 固件',
      'Search all settings, such as leveling, drying, empty-slot rotation, purge, RFID, SSH or ACE firmware',
    ),
    'aria-label': t('查找设置', 'Search settings'),
  });

  const restartBtn = el('button', {type: 'button', class: 'primary'}, t('重启 Klipper 使修改生效', 'Restart Klipper to apply'));
  const restartBanner = el('div', {class: 'u1-restart-banner row u1-between', hidden: true},
    el('strong', {}, t('存在已写入 ace.cfg 的静态参数修改，需重启 Klipper 生效。', 'Static settings saved to ace.cfg take effect after restarting Klipper.')),
    restartBtn);

  restartBtn.onclick = async () => {
    if (!(await ctx.confirm(t(
      '确认立即触发 Klipper 固件重启（FIRMWARE_RESTART）？请确保当前没有正在运行的打印任务。',
      'Restart Klipper firmware now (FIRMWARE_RESTART)? Make sure the printer is idle.',
    )))) return;
    restartBtn.disabled = true;
    try {
      await ctx.api('/printer/firmware_restart', {method: 'POST', body: {}});
      state.pendingKlipperRestart = false;
      updateRestartBanner();
      ctx.notice(t('已发送 Klipper 重启指令，连接将在数秒内恢复', 'Klipper restart requested. The connection should return in a few seconds.'));
    } catch (e) {
      ctx.notice(t('重启请求失败：', 'Could not request a restart: ') + e.message);
    } finally {
      restartBtn.disabled = false;
    }
  };

  function updateRestartBanner() {
    restartBanner.hidden = !state.pendingKlipperRestart;
  }

  const quickBar = el('div', {class: 'card u1-quickbar stack'},
    el('div', {class: 'row u1-between'},
      el('strong', {}, t('原生配置页入口', 'Original settings pages')),
      el('small', {class: 'muted'}, t('所有原厂 / PAXX / MultiACE / Fluidd 页面完整保留', 'Original printer, PAXX, MultiACE and Fluidd pages'))),
    el('div', {class: 'u1-quicklinks'},
      tile('aceconfig', t('MultiACE 参数', 'MultiACE settings')),
      el('div', {class: 'u1-quickgroup'},
        el('a', {class: 'u1-pill-link', href: '#paxx'}, t('PAXX 原生设置', 'PAXX settings')),
        externalPill(el, '/firmware-config/', t('新窗 ↗', 'New window ↗'))),
      el('div', {class: 'u1-quickgroup'},
        el('a', {class: 'u1-pill-link', href: '#multiace'}, t('MultiACE 原生面板', 'MultiACE panel')),
        externalPill(el, '/multiace/', t('新窗 ↗', 'New window ↗'))),
      el('div', {class: 'u1-quickgroup'},
        el('a', {class: 'u1-pill-link', href: '#fluidd'}, t('Fluidd/Mainsail 工作台', 'Fluidd/Mainsail workspace')),
        externalPill(el, '/?workspace=1', t('新窗 ↗', 'New window ↗')))));

  const subNav = el('nav', {class: 'u1-settings-nav', 'aria-label': t('设置分类', 'Settings categories')});
  const mainPane = el('div', {class: 'stack u1-settings-main'});
  const shell = el('div', {class: 'u1-settings-shell'}, subNav, mainPane);
  const rootWrap = el('section', {class: 'stack u1-settings-root'},
    el('article', {class: 'card stack'},
      el('div', {class: 'row u1-between'},
        el('h2', {}, t('统一设置中心', 'Settings')),
        el('small', {class: 'muted'}, t(
          'PAXX 系统设置 · MultiACE 参数 · ACE2K 固件 · 维护与升级',
          'PAXX system settings · MultiACE settings · ACE2K firmware · Maintenance and updates',
        ))),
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
      el('h2', {}, t('MultiACE 结构化参数', 'MultiACE settings')),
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

    const aceKeywords = ['ace', 'ace2k', t('固件', 'firmware'), t('烧写', 'flash'), '-r2', 'r2', t('空槽', 'empty slot'), t('旋转', 'rotation'), t('烘干', 'dry')];
    if (state.acefwCatalog && aceKeywords.some(k => query.includes(k) || k.includes(query))) {
      nodes.push(...renderAceFwSection(ctx, state, helpers));
    }
    const sysKeywords = ['ssh', 'klipper', 'moonraker', 'u1', t('升级', 'update'), t('固件', 'firmware'), t('日志', 'log'), 'tailscale', t('重启', 'restart')];
    if (sysKeywords.some(k => query.includes(k))) {
      nodes.push(...renderSystemOverviewSection(ctx, state));
    }

    if (!nodes.length) {
      nodes.push(el('p', {class: 'empty'}, t('未找到匹配的设备设置', 'No matching device settings')));
    }
    mainPane.replaceChildren(...nodes.filter(Boolean));
  }

  function renderActiveTab() {
    const nodes = [];
    const tab = state.activeTab;

    if (tab === 'overview') {
      if (state.paxxLoading && !state.paxxSchema && !state.paxxError) {
        nodes.push(el('p', {class: 'muted'}, t('正在读取设备设置…', 'Loading device settings…')));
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
          nodes.push(renderMultiAceGroupCard(ctx, t('预检同色副本策略', 'Preflight same-color spool allocation'), t(
            'MultiACE 打印预检对多色同色料盘的分配规则。',
            'Choose how MultiACE preflight assigns multiple spools of the same color.',
          ), pfItems, state, helpers));
        }
      } else {
        nodes.push(renderMultiAceNoticeIfMissing());
      }
      nodes.push(renderPreflightPrefsCard(ctx));
    } else if (tab === 'multiace') {
      if (!state.multiaceCatalog) {
        nodes.push(renderMultiAceNoticeIfMissing() || el('p', {class: 'muted'}, t('正在读取 MultiACE 参数…', 'Loading MultiACE settings…')));
      } else {
        nodes.push(renderHeadWiringCard(ctx, state, helpers));
        const mw = multiaceGroupById('mode_wiring');
        if (mw) {
          const coreItems = (mw.items || []).filter(i => !MODE_WIRING_UI_KEYS.has(i.key));
          nodes.push(renderMultiAceGroupCard(ctx, t('多色运行模式与硬件驱动', 'Multi-material mode and hardware drivers'), mw.description, coreItems, state, helpers));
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
        nodes.push(renderMultiAceGroupCard(ctx, t('耗材库、PA 同步与 RFID', 'Spool library, PA sync and RFID'), sr.description, spoolItems, state, helpers));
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
          nodes.push(renderMultiAceGroupCard(ctx, t('MultiACE 界面与编号偏好', 'MultiACE interface and numbering'), t('控制台语言、通道起始编号与宏布局。', 'Set the console language, first channel number and macro layout.'), uiItems, state, helpers));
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
        throw new Error(t('打印机没有返回可用设置', 'The printer returned no available settings'));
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
        state.multiaceNote = t('MultiACE 参数接口未连接：', 'Could not connect to MultiACE settings: ') + e.message;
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
        state.acefwNote = t('ACE 固件服务未连接：', 'Could not connect to the ACE firmware service: ') + e.message;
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
    else { state.systemOverviewNote = t('系统概览服务未连接：', 'Could not connect to the system overview service: ') + ov.reason.message; }
    if (act.status === 'fulfilled') { state.systemActions = act.value; state.systemActionsNote = ''; }
    else { state.systemActionsNote = t('系统动作服务未连接：', 'Could not connect to the system actions service: ') + act.reason.message; }
    if (files.status === 'fulfilled') state.firmwareFiles = files.value;
    if (fst.status === 'fulfilled') state.firmwareStatus = fst.value;
    if (files.status === 'rejected' && fst.status === 'rejected') {
      state.firmwareNote = t('本地固件升级服务未连接：', 'Could not connect to the local firmware update service: ') + files.reason.message;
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
  feed_speed:t('进料速度（mm/s）', 'Load speed (mm/s)'),retract_speed:t('回抽速度（mm/s）', 'Retract speed (mm/s)'),load_length:t('进料长度（mm）', 'Load length (mm)'),
  retract_length:t('完整退料长度（mm）', 'Full unload length (mm)'),swap_retract_length:t('换料回抽长度（mm）', 'Filament change retract length (mm)'),load_retry:t('进料重试次数', 'Load retries'),
  unload_retry:t('退料重试次数', 'Unload retries'),extrusion_retry:t('挤出重试次数', 'Extrusion retries'),dryer_temp:t('烘干温度（°C）', 'Drying temperature (°C)'),dryer_duration:t('烘干时长（分钟）', 'Drying time (minutes)')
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
  const content=el('div',{class:'stack'}), raw=el('textarea',{rows:18,spellcheck:false,'aria-label':t('ace.cfg 完整配置', 'Full ace.cfg configuration')});
  const form=el('div',{class:'grid'}), save=el('button',{class:'primary',type:'button',disabled:true},t('保存配置', 'Save configuration'));
  const rawPanel=el('details',{class:'panel'},el('summary',{},t('完整 ace.cfg', 'Full ace.cfg')),raw);
  const msg=el('p',{role:'status',class:'muted'});
  const refresh=el('button',{type:'button'},t('重新读取', 'Reload'));
  ctx.root.replaceChildren(el('section',{class:'stack'},el('div',{class:'links'},tile('devices',t('设备、驱动与固件', 'Devices, drivers and firmware')),tile('calibration',t('料管校准', 'Filament tube calibration'))),content));
  let revision='',base='',writing=false;
  function dirty(){save.disabled=writing || !revision || raw.value===base || !raw.value.trim();}
  function renderFields() {
    form.replaceChildren();
    for(const entry of scalarLines(raw.value)) {
      const input=el('input',{type:'number',step:'any',value:entry.value});
      input.oninput=()=>{
        const lines=raw.value.split('\n');
        lines[entry.n]=entry.prefix+input.value+entry.suffix; raw.value=lines.join('\n');
        input.setCustomValidity(input.value.trim() ? '':t('请输入数值', 'Enter a number'));dirty();
      };
      form.append(el('label',{class:'settings-fields'},PARAMS[entry.key],input));
    }
  }
  async function load() {
    refresh.disabled=true;save.disabled=true;
    try {
      const data=await ctx.api(MULTIACE_CONFIG_URL,{signal:ctx.signal});
      if (ctx.signal.aborted) return;
      if(typeof data.content!=='string' || !data.sha1) throw new Error(t(
        '当前服务未提供配置版本，无法核对并发修改',
        'The service did not provide a configuration revision. Concurrent changes cannot be checked.',
      ));
      // TEXTAREA normalizes CRLF. Remember the on-disk convention when saving.
      revision=data.sha1; base=data.content.replace(/\r\n/g,'\n');
      raw.dataset.crlf=String(data.content.includes('\r\n')); raw.value=base;
      renderFields();dirty();
      content.replaceChildren(el('article',{class:'card stack'},el('h2',{},t('送料与烘干默认值', 'Feed and drying defaults')),form),rawPanel,el('div',{class:'row'},save,refresh),msg);
    } catch(e) {
      if(!ctx.signal.aborted) {
        msg.textContent=e.message;
        if(!revision) content.replaceChildren(ctx.errorBox(e,load));
      }
    } finally {refresh.disabled=false;dirty();}
  }
  raw.oninput=()=>{renderFields();dirty();};
  refresh.onclick=async()=>{if (raw.value!==base && !await ctx.confirm(t('放弃未保存的修改并重新读取？', 'Discard unsaved changes and reload?'))) return; await load();};
  save.onclick=async()=>{
    if (writing || save.disabled) return;
    for (const input of form.querySelectorAll('input')) if (!input.reportValidity()) return;
    if (!await ctx.confirm(t('保存当前 ace.cfg？更改会写入打印机，部分参数在重启后生效。', 'Save ace.cfg to the printer? Some settings take effect after a restart.'))) return;
    const value=raw.value;
    const disk=raw.dataset.crlf==='true' ? value.replace(/\n/g,'\r\n') : value;
    writing=true;content.inert=true;dirty();
    try {
      const r=await ctx.api(MULTIACE_CONFIG_URL,{method:'PUT',body:{content:disk,base_sha1:revision,restart_klipper:false}});
      const check=await ctx.api(MULTIACE_CONFIG_URL);
      if (!r.sha1 || r.sha1!==check.sha1 || check.content!==disk) throw new Error(t(
        '未能从设备读回相同的配置，请重新读取',
        'The saved configuration could not be read back from the printer. Reload and try again.',
      ));
      revision=check.sha1;base=value;msg.textContent=t('配置已保存并读回确认。', 'Configuration saved and verified by readback.');
    } catch(e) {
      msg.textContent=e.status===409?t(
        '设备上的配置已被修改。请保留所需改动，重新读取后再保存。',
        'The configuration on the printer has changed. Keep a copy of your edits, reload and save again.',
      ):t('保存结果未确认：', 'Save could not be confirmed: ')+e.message;
    } finally {writing=false;content.inert=false;dirty();}
  };
  load();
}
