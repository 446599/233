import {mountCalibration} from './calibration.mjs';

const words = {
  zh: {title:'233 耗材状态', head:'喷头', slot:'槽', hubs:'料盒',
    start:'正在读取…', unavailable:'状态暂不可用', no_provider:'MultiACE 未启用', unsupported:'MultiACE 状态格式不受支持',
    online:'在线', offline:'离线', not_detected:'未检测到设备', unconfigured:'未配置插口', ambiguous:'插口映射冲突',
    unknown:'状态未知', empty:'无料', ready:'有料', loading:'进料中', unloading:'退料中', error:'异常',
    feeding:'送料中', assist:'辅助送料', no_sensor:'无入口传感器', loaded:'已装料',
    external:'外置供料', source_unknown:'有料 · 来源未知', load_failed:'进料失败', load:'装入', unload:'退回 ACE', eject:'完全退出 ACE', dry:'烘干', stopDry:'停止烘干', accepted:'已提交', failed:'操作失败', exiting:'正在完全退出 ACE', ejectDone:'ACE 入口确认无料', ejectUnconfirmed:'退出未确认；入口仍有料、设备身份变化或状态无法读取'},
  en: {title:'233 Filament Status', head:'Head', slot:'Slot', hubs:'ACE units',
    start:'Reading status…', unavailable:'Status unavailable', no_provider:'MultiACE is not enabled', unsupported:'Unsupported MultiACE status format',
    online:'Online', offline:'Offline', not_detected:'No unit detected', unconfigured:'Port not configured', ambiguous:'Port mapping conflict',
    unknown:'Unknown', empty:'Empty', ready:'Filament present', loading:'Loading', unloading:'Unloading', error:'Error',
    feeding:'Feeding', assist:'Feed assist', no_sensor:'No inlet sensor', loaded:'Loaded',
    external:'External feed', source_unknown:'Filament present · source unknown', load_failed:'Load failed', load:'Load', unload:'Unload to ACE', eject:'Fully eject from ACE', dry:'Dry', stopDry:'Stop drying', accepted:'Submitted', failed:'Action failed', exiting:'Fully ejecting from ACE', ejectDone:'ACE inlet confirmed empty', ejectUnconfirmed:'Eject unconfirmed: inlet occupied, unit changed, or status unavailable'},
};

const colorPattern = /^#[0-9a-f]{6}$/i;
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const numbered = (label, i) => label + ' ' + (i + 1);
const slotName = (jack, slot, w) => jack + ' · ' + numbered(w.slot, slot);
const ejectReasons = {
  zh: {inlet_occupied:'退出未确认，入口仍有料', head_not_clear:'退出未确认，喷头未确认无料',
    unit_changed:'退出未确认，料盒身份发生变化'},
  en: {inlet_occupied:'Eject unconfirmed: filament at inlet', head_not_clear:'Eject unconfirmed: check the toolhead',
    unit_changed:'Eject unconfirmed: ACE unit changed'},
};

function requestHeaders() {
  try {
    const token = localStorage.getItem('user-token-' + location.host.replace(/[^a-zA-Z0-9]/g, '_'));
    if (token) return {Authorization:'Bearer ' + token};
  } catch {}
  return {};
}

function showActionMessage(element, message, error = false) {
  element.textContent = message;
  element.hidden = !message;
  element.classList.toggle('message-error', error);
}
function addMaterial(parent, {color, material}) {
  if (!material && !colorPattern.test(color || '')) return;
  const line = make('p', material);
  if (colorPattern.test(color || '')) {
    const chip = make('span', '', 'chip');
    chip.style.backgroundColor = color;
    chip.title = color;
    line.prepend(chip);
  }
  parent.append(line);
}

function actionButton(label, handler, disabled = false) {
  const b = make('button', label);
  b.type = 'button';
  b.disabled = disabled;
  b.addEventListener('click', handler);
  return b;
}

export function paint(roots, snapshot, lang, onAction, pending, requestError) {
  const w = words[lang] || words.zh;
  const state = value => w[value] || w.unknown;
  roots.status.textContent = !snapshot ? w.start : snapshot.health === 'live' ? 'MultiACE' : state(snapshot.health);
  roots.heads.setAttribute('aria-label', w.head);
  roots.hubs.setAttribute('aria-label', w.hubs);
  const {active, last} = snapshot?.operation || {};
  const busy = pending || !!active;
  const calibrationState = snapshot?.calibration?.state || 'idle';
  const routeBusy = busy || !['idle','complete','verified'].includes(calibrationState)
    || !['standby', 'idle', 'complete', 'cancelled'].includes(snapshot?.print_state);
  const report = active || last;
  if (requestError) {
    showActionMessage(roots.actionMessage, requestError, true);
  } else if (report?.target?.action === 'eject') {
    const target = slotName(report.target.jack, report.target.slot, w);
    const outcome = active ? w.exiting
      : report.state === 'inlet_empty' ? w.ejectDone
      : ejectReasons[lang]?.[report.outcome] || w.ejectUnconfirmed;
    showActionMessage(roots.actionMessage, target + ' · ' + outcome, report.state === 'unconfirmed');
  } else {
    showActionMessage(roots.actionMessage, report?.error || (pending || report ? w.accepted : ''),
      !!report?.error);
  }
  const heads = (snapshot?.heads || []).map(head => {
    const card = make('article', '', head.state === 'loaded' && head.ace_driven !== false ? 'card loaded' : 'card');
    card.dataset.head = head.head;
    card.append(make('h2', numbered(w.head, head.head)), make('p', state(head.state)));
    if (head.state === 'loaded' && head.ace_driven !== false) {
      card.append(make('p', head.source.jack + ' · ' + numbered(w.slot, head.source.slot)));
      addMaterial(card, head);
      card.append(actionButton(w.unload, () => onAction({action:'unload', head:head.head,
        jack:head.source.jack, slot:head.source.slot,
        unit_key:snapshot.hubs.find(h => h.jack === head.source.jack)?.unit?.key}), routeBusy));
    }
    return card;
  });
  const hubs = (snapshot?.hubs || []).map(hub => {
    const card = make('article', '', 'card');
    card.dataset.jack = hub.jack;
    card.append(make('h2', 'ACE ' + hub.jack.slice(1) + ' · ' + hub.jack), make('p', state(hub.state)));
    if (hub.state === 'online' && hub.unit?.has_dryer === true) {
      card.append(actionButton(w.dry, () => onAction({action:'dry_start', jack:hub.jack, unit_key:hub.unit.key, temp:65, duration:60}), routeBusy));
      card.append(actionButton(w.stopDry, () => onAction({action:'dry_stop', jack:hub.jack, unit_key:hub.unit.key}), busy));
    }
    if (hub.unit?.model) card.append(make('p', hub.unit.model));
    if (hub.slots.length) {
      const grid = make('div', '', 'slots');
      for (const slot of hub.slots) {
        const box = make('div', '', slot.loaded_heads.length ? 'slot loaded' : 'slot');
        box.dataset.slot = slot.slot;
        box.append(make('strong', numbered(w.slot, slot.slot)), make('p', state(slot.state)));
        if (slot.loaded_heads.length) box.append(make('p', slot.loaded_heads.map(h => numbered(w.head, h)).join(' / ')));
        addMaterial(box, slot);
        if (slot.rfid?.rfid === 2 && slot.rfid.ident_src !== 'spool') box.append(make('p', 'RFID'));
        if (slot.eject_locked) box.append(make('p', lang === 'en' ? 'Eject locked in MultiACE' : 'MultiACE 已锁定此槽退出'));
        if (slot.state === 'ready' && !slot.eject_locked) {
          box.append(actionButton(w.eject, () => {
            const headNames = slot.loaded_heads.map(h => numbered(w.head, h)).join(', ');
            const detail = headNames
              ? (lang === 'en'
                ? `${headNames} is fed from this slot. MultiACE will unload that head first, then eject until the inlet sensor reads empty and perform its configured extra pull. Continue?`
                : `${headNames} 正由此槽供料。MultiACE 会先从喷头退料，再退出耗材直至入口传感器确认无料，并执行已配置的额外回撤。继续吗？`)
              : (lang === 'en'
                ? 'Withdraw this spool until the inlet sensor reads empty, then perform its configured extra pull?'
                : '退料直至 ACE 入口传感器确认无料，然后执行已配置的额外回撤，确认继续吗？');
            if (window.confirm(slotName(hub.jack, slot.slot, w) + '\n\n' + detail))
              onAction({action:'eject', jack:hub.jack,
              slot:slot.slot, unit_key:hub.unit.key});
          }, routeBusy));
        }
        if (snapshot?.heads && slot.state === 'ready' && !slot.loaded_heads.length) {
          for (const head of snapshot.heads.filter(row => row.state === 'empty' && row.ace_driven !== false)) {
            box.append(actionButton(w.load + ' ' + numbered(w.head, head.head),
              () => onAction({action:'load', head:head.head, jack:hub.jack, slot:slot.slot, unit_key:hub.unit.key}), routeBusy));
          }
        }
        grid.append(box);
      }
      card.append(grid);
    }
    return card;
  });
  roots.heads.replaceChildren(...heads);
  roots.hubs.replaceChildren(...hubs);
}

function mount() {
  const roots = {
    status: document.getElementById('status'), heads: document.getElementById('heads'),
    hubs: document.getElementById('hubs'), title: document.getElementById('title'),
    language: document.getElementById('language'),
    actionMessage: document.getElementById('action-message'),
    materialView: document.getElementById('material-view'),
    calibrationView: document.getElementById('calibration-view'),
    tabMaterial: document.getElementById('tab-material'),
    tabCalibration: document.getElementById('tab-calibration'),
    calibrationDescription: document.getElementById('calibration-description'),
    calibrationState: document.getElementById('calibration-state'),
    calibrationMeasurements: document.getElementById('calibration-measurements'),
    routeHint: document.getElementById('calibration-hint'),
    calibrationMessage: document.getElementById('calibration-message'),
    calibrationControls: document.getElementById('calibration-controls'),
    calJack: document.getElementById('cal-jack'), calSlot: document.getElementById('cal-slot'),
    calHead: document.getElementById('cal-head'), calScope: document.getElementById('cal-scope'),
  };
  if (!roots.status) return;
  const api = location.pathname === '/' ? '/v1/material' : '/u1/plugin/api/v1/material';
  let snapshot, previous, timer, stopped = false;
  try { roots.language.value = localStorage.getItem('233-ui.locale') === 'en' ? 'en' : 'zh'; } catch {}
  const actionApi = location.pathname === '/' ? '/v1/action' : '/u1/plugin/api/v1/action';
  const calibrationApi = location.pathname === '/' ? '/v1/calibration' : '/u1/plugin/api/v1/calibration';
  const calibrationActionApi = location.pathname === '/' ? '/v1/calibration/action' : '/u1/plugin/api/v1/calibration/action';
  mountCalibration(roots, {requestHeaders, calibrationApi, calibrationActionApi});
  let actionBusy = false;
  let requestError = '';
  const runAction = async body => {
    if (actionBusy) return;
    actionBusy = true;
    requestError = '';
    render();
    try {
      const r = await fetch(actionApi, {method:'POST',
        headers:{...requestHeaders(), 'Content-Type':'application/json'},
        body:JSON.stringify(body), cache:'no-store', signal:AbortSignal.timeout(10000)});
      const result = await r.json();
      if (!r.ok) throw new Error(result.error || ('HTTP ' + r.status));
    } catch (error) {
      requestError = error.message || words[roots.language.value].failed;
    } finally {
      actionBusy = false;
      render();
    }
  };
  const render = () => {
    const lang = roots.language.value;
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-Hans';
    document.title = roots.title.textContent = words[lang].title;
    paint(roots, snapshot, lang, runAction, actionBusy, requestError);
  };
  roots.language.addEventListener('change', () => {
    try { localStorage.setItem('233-ui.locale', roots.language.value); } catch {}
    render();
  });
  const refresh = async () => {
    try {
      const response = await fetch(api, {headers:requestHeaders(), cache:'no-store',
        signal:AbortSignal.timeout(3000)});
      if (!response.ok) throw new Error('HTTP ' + response.status);
      snapshot = await response.json();
      if (snapshot.schema !== 1) snapshot = {health:'unsupported'};
    } catch { snapshot = {health:'unavailable'}; }
    const next = JSON.stringify(snapshot);
    if (next !== previous) render();
    previous = next;
    if (!stopped) timer = setTimeout(refresh, 1500);
  };
  addEventListener('pagehide', () => { stopped = true; clearTimeout(timer); });
  addEventListener('pageshow', event => {
    if (!event.persisted) return;
    stopped = false;
    snapshot = undefined;
    previous = undefined;
    render();
    refresh();
  });
  render();
  refresh();
}

if (typeof document !== 'undefined') mount();
