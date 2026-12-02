import { t } from './i18n.js';

export const MULTIACE_CATALOG_URL = '/multiace/api/settings/catalog';
export const MULTIACE_APPLY_URL = '/multiace/api/settings/apply';
export const MULTIACE_CONFIG_URL = '/multiace/api/config';

async function applyMultiAce(ctx, state, helpers, payload, okMsg) {
  const body = {
    base_sha1: state.multiaceCatalog?.sha1 || '',
    restart_klipper: false,
    ...payload,
  };
  const res = await ctx.api(MULTIACE_APPLY_URL, {method: 'POST', body});
  if (res.sha1 && state.multiaceCatalog) state.multiaceCatalog.sha1 = res.sha1;
  if (res.needs_restart) {
    state.pendingKlipperRestart = true;
    helpers.updateRestartBanner?.();
  }
  ctx.notice(okMsg || (res.messages && res.messages.length ? res.messages.join(t('；', '; ')) : t('MultiACE 设置已应用', 'MultiACE settings applied')));
  await helpers.reloadMultiAce?.();
  return res;
}

function effectBadge(el, effect) {
  const isLive = effect === 'live';
  return el('span', {
    class: 'u1-badge ' + (isLive ? 'u1-badge-live' : 'u1-badge-restart'),
  }, isLive ? t('实时生效', 'Applies immediately') : t('需重启 Klipper', 'Klipper restart required'));
}

function settingControlRow(ctx, item, state, helpers) {
  const {el} = ctx;
  let currentVal = item.value;
  const saveBtn = el('button', {type: 'button', class: 'primary', disabled: true}, t('保存', 'Save'));
  let inputEl;
  const readVal = () => {
    if (item.type === 'bool') return Boolean(inputEl.checked);
    if (item.type === 'int') return Number.parseInt(inputEl.value, 10);
    if (item.type === 'float') return Number.parseFloat(inputEl.value);
    if (item.type === 'select') {
      const opts = item.options || [];
      if (opts.length && typeof opts[0].value === 'number') return Number(inputEl.value);
      return inputEl.value;
    }
    return inputEl.value.trim();
  };
  const isDirty = () => {
    const v = readVal();
    if ((item.type === 'int' || item.type === 'float') && !Number.isFinite(v)) return true;
    return v !== currentVal;
  };
  const syncDirty = () => { saveBtn.disabled = !isDirty(); };

  if (item.type === 'bool') {
    inputEl = el('input', {type: 'checkbox', checked: Boolean(currentVal), 'aria-label': item.label});
    inputEl.onchange = syncDirty;
  } else if (item.type === 'select') {
    inputEl = el('select', {'aria-label': item.label});
    for (const opt of item.options || []) {
      inputEl.append(el('option', {
        value: String(opt.value),
        selected: String(opt.value) === String(currentVal),
      }, opt.label));
    }
    inputEl.onchange = syncDirty;
  } else if (item.type === 'int' || item.type === 'float') {
    inputEl = el('input', {
      type: 'number',
      value: String(currentVal ?? ''),
      min: item.min ?? undefined,
      max: item.max ?? undefined,
      step: item.step ?? (item.type === 'int' ? '1' : 'any'),
      'aria-label': item.label,
    });
    inputEl.oninput = syncDirty;
  } else {
    inputEl = el('input', {
      type: 'text',
      value: String(currentVal ?? ''),
      'aria-label': item.label,
    });
    inputEl.oninput = syncDirty;
  }

  saveBtn.onclick = async () => {
    if (saveBtn.disabled) return;
    const nextVal = readVal();
    if (item.type === 'int' || item.type === 'float') {
      if (!Number.isFinite(nextVal)) { ctx.notice(t('请输入有效的数值', 'Enter a valid number')); return; }
      if (item.type === 'int' && !Number.isInteger(nextVal)) { ctx.notice(t('请输入整数', 'Enter a whole number')); return; }
      if (item.min != null && nextVal < item.min) { ctx.notice(t(`${item.label}不能小于 ${item.min}`, `${item.label} must be at least ${item.min}`)); return; }
      if (item.max != null && nextVal > item.max) { ctx.notice(t(`${item.label}不能大于 ${item.max}`, `${item.label} must be at most ${item.max}`)); return; }
    }
    if (item.key === 'wiggle_scheme' && !/^[EA]+$/i.test(String(nextVal))) {
      ctx.notice(t('摆动序列只能包含字母 E 和 A', 'The wiggle sequence can contain only E and A'));
      return;
    }
    if (item.effect === 'restart') {
      const ok = await ctx.confirm(t(`修改「${item.label}」将写入 ace.cfg，需重启 Klipper 后生效。是否继续？`, `Save “${item.label}” to ace.cfg? This change takes effect after Klipper restarts.`));
      if (!ok) return;
    }
    saveBtn.disabled = true;
    try {
      await applyMultiAce(ctx, state, helpers, {updates: [{key: item.key, value: nextVal}]});
      currentVal = nextVal;
    } catch (e) {
      ctx.notice(e.status === 409 ? t('配置文件已被其他端修改，请刷新后重试', 'The configuration changed elsewhere. Refresh and try again.') : e.message);
    } finally {
      syncDirty();
    }
  };

  const controlWrap = el('div', {class: 'u1-control-pair'},
    item.type === 'bool'
      ? el('label', {class: 'u1-check-label'}, inputEl, el('span', {}, t('启用', 'Enable')))
      : el('div', {class: 'u1-input-unit'}, inputEl, item.unit ? el('span', {class: 'muted'}, item.unit) : null),
    saveBtn);

  return el('div', {class: 'settings-row'},
    el('div', {},
      el('div', {class: 'row u1-title-badges'}, el('h3', {}, item.label), effectBadge(el, item.effect)),
      el('p', {}, item.description || '')),
    controlWrap);
}

export function renderMultiAceGroupCard(ctx, title, description, items, state, helpers, {showAll = false} = {}) {
  const {el} = ctx;
  if (!items || !items.length) return null;
  const card = el('article', {class: 'card stack settings-card'});
  card.append(el('div', {}, el('h2', {}, title), description ? el('p', {class: 'muted'}, description) : null));
  const basic = showAll ? items : items.filter(i => !i.advanced);
  const adv = showAll ? [] : items.filter(i => i.advanced);
  for (const item of basic) card.append(settingControlRow(ctx, item, state, helpers));
  if (adv.length) {
    const det = el('details', {class: 'u1-subcard'}, el('summary', {}, t(`进阶参数（${adv.length} 项）`, `Advanced settings (${adv.length})`)));
    for (const item of adv) det.append(settingControlRow(ctx, item, state, helpers));
    card.append(det);
  }
  return card;
}

export function renderHeadWiringCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const heads = cat.heads || [];
  const card = el('article', {class: 'card stack settings-card'});
  card.append(el('div', {},
    el('h2', {}, t('四喷头路由映射（T0–T3）', 'Toolhead routing (T0–T3)')),
    el('p', {class: 'muted'}, t('按喷头实时切换接入 ACE 料盒、手动直插（TPU）或原厂侧送料器。', 'Choose an ACE, direct feed (TPU), or the stock side feeder for each toolhead. Changes take effect immediately.'))));

  const grid = el('div', {class: 'u1-head-grid'});
  for (const h of heads) {
    const currentKind = h.manual ? 'manual' : h.feeder ? 'feeder' : 'ace';
    const kindSel = el('select', {'aria-label': t(`${h.name} 输入源`, `${h.name} feed source`)});
    for (const [val, lbl] of [['ace', t('ACE 料盒', 'ACE')], ['manual', t('手动直插 / TPU', 'Direct feed / TPU')], ['feeder', t('原厂侧送料器', 'Stock side feeder')]]) {
      kindSel.append(el('option', {value: val, selected: currentKind === val}, lbl));
    }
    const aceSel = el('select', {'aria-label': t(`${h.name} 绑定料盒`, `${h.name} assigned ACE`)});
    for (let i = 0; i < 4; i++) {
      aceSel.append(el('option', {value: String(i), selected: Number(h.ace_index) === i}, `ACE ${i + 1}`));
    }
    aceSel.hidden = kindSel.value !== 'ace';
    kindSel.onchange = () => { aceSel.hidden = kindSel.value !== 'ace'; };

    const applyBtn = el('button', {type: 'button'}, t('应用路由', 'Apply routing'));
    applyBtn.onclick = async () => {
      const kind = kindSel.value;
      const aceIdx = Number(aceSel.value);
      const desc = kind === 'ace' ? `ACE ${aceIdx + 1}` : kind === 'manual' ? t('手动直插 / TPU', 'Direct feed / TPU') : t('原厂侧送料器', 'Stock side feeder');
      if (!(await ctx.confirm(t(`将喷头 ${h.name} 路由改为「${desc}」？`, `Change the feed source for ${h.name} to ${desc}?`)))) return;
      applyBtn.disabled = true;
      try {
        const hw = {head: h.idx, kind};
        if (kind === 'ace') hw.ace = aceIdx;
        await applyMultiAce(ctx, state, helpers, {head_wiring: hw}, t(`已更新 ${h.name} 路由 → ${desc}`, `Feed source updated for ${h.name} → ${desc}`));
      } catch (e) {
        ctx.notice(e.message);
      } finally {
        applyBtn.disabled = false;
      }
    };

    const src = h.source;
    const srcTxt = src
      ? t(`当前供料：ACE ${Number(src.ace_index) + 1} · 槽 ${Number(src.slot) + 1}`,
        `Current source: ACE ${Number(src.ace_index) + 1} · Slot ${Number(src.slot) + 1}`)
      : t('当前未加载料盒槽位', 'No ACE slot loaded');
    grid.append(el('div', {class: 'u1-subpanel stack'},
      el('div', {class: 'row u1-between'},
        el('strong', {}, h.name),
        effectBadge(el, 'live')),
      el('small', {class: 'muted'}, srcTxt),
      el('div', {class: 'stack'}, kindSel, aceSel, applyBtn)));
  }
  card.append(grid);
  return card;
}

export function renderBgSwapCard(ctx, state, helpers, bgItems = []) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const bg = cat.bg_swap || {};
  const enabledSet = new Set(bg.enabled_heads || []);
  const det = el('details', {class: 'card stack settings-card u1-subcard'});
  const summary = el('summary', {},
    t('后台换料', 'Background filament changes') + ' [ace_bg_swap]'
    + (bg.version ? ' · v' + bg.version : '')
    + (bg.available ? '' : t('（未启用模块）', ' (module disabled)')));
  det.append(summary);

  const headRow = el('div', {class: 'row'});
  for (let h = 0; h < 4; h++) {
    const chk = el('input', {type: 'checkbox', checked: enabledSet.has(h)});
    chk.onchange = async () => {
      const next = chk.checked;
      if (!(await ctx.confirm(t(`${next ? '启用' : '关闭'} T${h} 后台预换料？`, `${next ? 'Enable' : 'Disable'} background preloading on T${h}?`)))) {
        chk.checked = !next;
        return;
      }
      try {
        await applyMultiAce(ctx, state, helpers, {bg_head: {head: h, enabled: next}}, t(`已${next ? '启用' : '关闭'} T${h} 后台预换料`, `Background preloading ${next ? 'enabled' : 'disabled'} on T${h}`));
      } catch (e) {
        chk.checked = !next;
        ctx.notice(e.message);
      }
    };
    headRow.append(el('label', {class: 'u1-check-chip'}, chk, el('span', {}, t(`T${h} 后台换料`, `T${h} background filament changes`))));
  }
  det.append(el('div', {class: 'stack'},
    el('div', {class: 'row u1-title-badges'}, el('h3', {}, t('按喷头启用后台预换料', 'Enable background preloading by toolhead')), effectBadge(el, 'live')),
    headRow));

  for (const item of bgItems) det.append(settingControlRow(ctx, item, state, helpers));
  return det;
}

export function renderTipformCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const tf = cat.tipform || {supported: false, mode: 'stock', tables: {}};
  const det = el('details', {class: 'card stack settings-card u1-subcard'},
    el('summary', {}, t(`Tipform 塑形配置（当前：${tf.mode === 'custom' ? '自定义表' : '原厂序列'}）`,
      `Tipform settings (${tf.mode === 'custom' ? 'Custom tables' : 'Stock sequence'})`)));

  if (!tf.supported) {
    det.append(el('p', {class: 'muted'}, t('当前固件未加载 ace_tipform 模块。', 'The current firmware has no ace_tipform module loaded.')), ctx.tile('calibration', t('料管长度校准', 'Calibrate filament path length')));
    return det;
  }

  const modeSel = el('select', {'aria-label': t('Tipform 模式', 'Tipform mode')});
  modeSel.append(
    el('option', {value: 'stock', selected: tf.mode !== 'custom'}, t('stock（原厂成尖序列）', 'Stock tip-forming sequence')),
    el('option', {value: 'custom', selected: tf.mode === 'custom'}, t('custom（自定义材料塑形表）', 'Custom tip-forming tables')));

  const tableList = el('div', {class: 'stack'});
  const entries = Object.entries(tf.tables || {});
  if (!entries.length) entries.push(['pla', '']);

  function addTableRow(name = '', spec = '') {
    const nameIn = el('input', {type: 'text', value: name, placeholder: t('材料键名，如 pla / petg@ace2k', 'Material key, e.g. pla / petg@ace2k')});
    const specIn = el('input', {type: 'text', value: spec, placeholder: t('成尖动作表，留空保存则移除', 'Tip-forming sequence. Leave blank to remove.')});
    const delBtn = el('button', {type: 'button'}, t('删除', 'Delete'));
    const row = el('div', {class: 'u1-tipform-row'}, nameIn, specIn, delBtn);
    delBtn.onclick = () => row.remove();
    tableList.append(row);
  }
  for (const [k, v] of entries) addTableRow(k, v);

  const addBtn = el('button', {type: 'button'}, t('新增材料表', 'Add material table'));
  addBtn.onclick = () => addTableRow('', '');
  const saveBtn = el('button', {type: 'button', class: 'primary'}, t('保存 Tipform', 'Save Tipform'));
  saveBtn.onclick = async () => {
    const tables = {};
    for (const row of tableList.querySelectorAll('.u1-tipform-row')) {
      const [n, s] = row.querySelectorAll('input');
      const key = n.value.trim();
      const val = s.value.trim();
      if (key && val) tables[key] = val;
    }
    if (!(await ctx.confirm(t('保存 Tipform 配置并尝试热重载？', 'Save the Tipform settings and try reloading them now?')))) return;
    saveBtn.disabled = true;
    try {
      const res = await ctx.api('/multiace/api/tipform', {
        method: 'POST',
        body: {mode: modeSel.value, tables, restart_klipper: false},
      });
      if (!res.reloaded) {
        state.pendingKlipperRestart = true;
        helpers.updateRestartBanner?.();
      }
      ctx.notice(res.reloaded ? t('Tipform 已保存并实时重载', 'Tipform settings saved and reloaded') : t('Tipform 已写入 ace.cfg，需重启 Klipper 生效', 'Tipform settings saved to ace.cfg. Restart Klipper to apply them.'));
      await helpers.reloadMultiAce?.();
    } catch (e) {
      ctx.notice(e.message);
    } finally {
      saveBtn.disabled = false;
    }
  };

  det.append(
    el('label', {class: 'stack'}, el('span', {}, t('成尖模式', 'Tip-forming mode')), modeSel),
    el('div', {class: 'stack'}, el('strong', {}, t('材料成尖表', 'Tip-forming tables by material')), tableList),
    el('div', {class: 'row'}, addBtn, saveBtn),
    ctx.tile('calibration', t('料管长度校准', 'Calibrate filament path length')));
  return det;
}

export function renderPerAceDryerCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat || !Array.isArray(cat.aces) || !cat.aces.length) return null;

  const card = el('article', {class: 'card stack settings-card'});
  card.append(el('div', {},
    el('h2', {}, t('单台 ACE 自动除湿与空槽旋转', 'Auto drying and empty-slot rotation by ACE')),
    el('p', {class: 'muted'}, t('按每台 ACE 独立设置湿度自动触发除湿阈值、烘干温度（安全上限 65 °C）以及空入口持续旋转。', 'Set humidity thresholds, drying temperature (up to 65 °C), and continuous rotation for slots with empty inlets on each ACE.'))));

  const masters = cat.aces.filter(a => a.has_humidity);

  for (const unit of cat.aces) {
    const ad = unit.auto_dry || {};
    const rawMax = Number(unit.dryer_max_temp);
    const maxTemp = Number.isFinite(rawMax) && rawMax >= 35 ? Math.min(65, Math.floor(rawMax)) : 65;

    const panel = el('div', {class: 'u1-subpanel stack'});
    const statusParts = [unit.model || unit.protocol || t('未知型号', 'Unknown model')];
    if (unit.firmware) statusParts.push('FW ' + unit.firmware);
    const effRh = unit.humidity_effective ?? unit.humidity;
    if (effRh != null) statusParts.push(t(`湿度 ${effRh}%`, `Humidity ${effRh}%`));
    panel.append(el('div', {class: 'row u1-between'},
      el('div', {class: 'row u1-title-badges'},
        el('strong', {}, unit.label || `ACE ${unit.idx + 1}`),
        el('span', {class: 'u1-badge ' + (unit.connected ? 'u1-badge-live' : 'u1-badge-muted')}, unit.connected ? t('在线', 'Online') : t('离线', 'Offline')),
        unit.auto_dry_running ? el('span', {class: 'u1-badge u1-badge-live'}, t('自动除湿中', 'Auto drying')) : null),
      el('small', {class: 'muted'}, statusParts.join(' · '))));

    if (!unit.has_dryer) {
      panel.append(el('p', {class: 'muted'}, t('此料盒不带烘干单元。', 'This ACE does not have a dryer.')));
      card.append(panel);
      continue;
    }

    const enabledChk = el('input', {type: 'checkbox', checked: Boolean(ad.enabled)});
    const tempIn = el('input', {
      type: 'number', min: '35', max: String(maxTemp), step: '1',
      value: String(Math.min(maxTemp, Math.max(35, Number(ad.temp ?? 50)))),
    });

    let rhStartIn = null, rhEndIn = null, masterSel = null, addTimeIn = null;
    const fieldsGrid = el('div', {class: 'u1-inline-grid'});
    fieldsGrid.append(el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t(`目标温度 (35–${maxTemp}°C)`, `Target temperature (35–${maxTemp} °C)`)), tempIn));

    if (unit.has_humidity) {
      rhStartIn = el('input', {type: 'number', min: '5', max: '95', step: '1', value: String(ad.rh_start ?? 45)});
      rhEndIn = el('input', {type: 'number', min: '1', max: '94', step: '1', value: String(ad.rh_end ?? 25)});
      fieldsGrid.append(
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('触发湿度 (%)', 'Start humidity (%)')), rhStartIn),
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('停止湿度 (%)', 'Stop humidity (%)')), rhEndIn));
    } else {
      masterSel = el('select', {'aria-label': t(`${unit.label} 湿度主控盒`, `${unit.label} humidity reference ACE`)});
      masterSel.append(el('option', {value: '-1', selected: (ad.master ?? -1) < 0}, t('不跟随（禁用）', 'None (disabled)')));
      for (const m of masters) {
        masterSel.append(el('option', {value: String(m.idx), selected: Number(ad.master) === m.idx}, m.label || `ACE ${m.idx + 1}`));
      }
      addTimeIn = el('input', {type: 'number', min: '0', max: '600', step: '5', value: String(ad.add_time ?? 0)});
      fieldsGrid.append(
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('跟随湿度主盒', 'Humidity reference ACE')), masterSel),
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('续烘时长 (分钟)', 'Extra drying time (min)')), addTimeIn));
    }

    const saveDryBtn = el('button', {type: 'button', class: 'primary'}, t('保存自动除湿', 'Save auto drying settings'));
    saveDryBtn.onclick = async () => {
      const tempVal = Number.parseInt(tempIn.value, 10);
      if (!Number.isInteger(tempVal) || tempVal < 35 || tempVal > maxTemp) {
        ctx.notice(t(`温度范围必须为 35–${maxTemp} °C`, `Temperature must be between 35 and ${maxTemp} °C`));
        return;
      }
      const payload = {ace: unit.idx, enabled: enabledChk.checked, temp: tempVal};
      if (unit.has_humidity) {
        const rs = Number.parseFloat(rhStartIn.value);
        const re = Number.parseFloat(rhEndIn.value);
        if (!Number.isFinite(rs) || !Number.isFinite(re) || rs < 5 || rs > 95 || re < 1 || re > 94 || re >= rs) {
          ctx.notice(t('湿度阈值无效：停止湿度必须严格小于触发湿度', 'Stop humidity must be lower than start humidity.'));
          return;
        }
        payload.rh_start = rs;
        payload.rh_end = re;
      } else {
        payload.master = Number.parseInt(masterSel.value, 10);
        payload.add_time = Number.parseInt(addTimeIn.value, 10) || 0;
      }
      saveDryBtn.disabled = true;
      try {
        await applyMultiAce(ctx, state, helpers, {auto_dry: payload}, t(`已更新 ${unit.label} 自动除湿`, `Auto drying settings updated for ${unit.label}`));
      } catch (e) {
        ctx.notice(e.message);
      } finally {
        saveDryBtn.disabled = false;
      }
    };

    const rotRow = el('div', {class: 'row u1-between'});
    if (unit.dry_rotation_supported) {
      const rotChk = el('input', {type: 'checkbox', checked: Boolean(unit.dry_rotation_enabled)});
      rotChk.onchange = async () => {
        const next = rotChk.checked;
        if (!(await ctx.confirm(t(`${unit.label} ${next ? '开启' : '关闭'}空槽烘干旋转？`, `${next ? 'Enable' : 'Disable'} empty-slot rotation while drying on ${unit.label}?`)))) {
          rotChk.checked = !next;
          return;
        }
        try {
          await applyMultiAce(ctx, state, helpers, {dry_rotation: {ace: unit.idx, enabled: next}},
            t(`已${next ? '开启' : '关闭'} ${unit.label} 空槽烘干旋转`, `Empty-slot rotation ${next ? 'enabled' : 'disabled'} on ${unit.label}`));
        } catch (e) {
          rotChk.checked = !next;
          ctx.notice(e.message);
        }
      };
      rotRow.append(el('label', {class: 'u1-check-label'}, rotChk, el('span', {}, t('空槽烘干旋转（空入口持续旋转）', 'Rotate continuously while drying if the slot inlet is empty'))), effectBadge(el, 'live'));
    } else {
      rotRow.append(el('small', {class: 'muted'}, t('这台 ACE 的当前固件不支持空槽旋转。标准 ACE 2 Pro 可查看下方的固件选项。', 'This ACE firmware does not support empty-slot rotation. For a standard ACE 2 Pro, see the firmware options below.')));
    }

    panel.append(
      el('div', {class: 'row u1-between'},
        el('label', {class: 'u1-check-label'}, enabledChk, el('span', {}, t('启用自动除湿', 'Enable auto drying'))),
        effectBadge(el, 'live')),
      fieldsGrid,
      el('div', {class: 'row u1-between'}, saveDryBtn),
      rotRow);
    card.append(panel);
  }
  return card;
}

export function renderSpoolmanCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const sm = cat.spoolman || {};
  const card = el('article', {class: 'card stack settings-card'});
  const statusTxt = el('p', {class: 'muted'},
    t(`当前模式：${sm.mode || 'local'} · 地址：${sm.url || '未配置'} · 自动同步：${sm.auto_sync ? '开启' : '关闭'}`,
      `Mode: ${sm.mode || 'local'} · URL: ${sm.url || 'Not configured'} · Auto-sync: ${sm.auto_sync ? 'On' : 'Off'}`));
  const out = el('p', {class: 'muted u1-wrap'});
  const pingBtn = el('button', {type: 'button'}, t('测试连接 (Ping)', 'Test connection'));
  const syncBtn = el('button', {type: 'button'}, t('双向同步', 'Sync both ways'));
  const pushBtn = el('button', {type: 'button'}, t('推送消耗', 'Push usage'));

  pingBtn.onclick = async () => {
    pingBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/spoolman/ping');
      out.textContent = r.ok ? t(`连接成功 · Spoolman v${r.version || '未知'}`, `Connected · Spoolman v${r.version || 'unknown'}`) : t(`未连接：${r.reason || '无响应'}`, `Not connected: ${r.reason || 'No response'}`);
    } catch (e) { out.textContent = t('探测失败：', 'Connection test failed: ') + e.message; }
    finally { pingBtn.disabled = false; }
  };
  syncBtn.onclick = async () => {
    syncBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/spoolman/sync', {method: 'POST', body: {pull: true, push: true}});
      out.textContent = t('双向同步完成：', 'Two-way sync complete: ') + JSON.stringify(r);
      ctx.notice(t('Spoolman 同步完成', 'Spoolman sync complete'));
      await helpers.reloadMultiAce?.();
    } catch (e) { out.textContent = t('同步失败：', 'Sync failed: ') + e.message; ctx.notice(e.message); }
    finally { syncBtn.disabled = false; }
  };
  pushBtn.onclick = async () => {
    pushBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/spoolman/push', {method: 'POST', body: {}});
      out.textContent = t('推送结果：', 'Push result: ') + JSON.stringify(r);
      ctx.notice(t('已触发消耗推送', 'Filament usage push requested'));
    } catch (e) { out.textContent = t('推送失败：', 'Push failed: ') + e.message; ctx.notice(e.message); }
    finally { pushBtn.disabled = false; }
  };

  card.append(el('h2', {}, t('Spoolman 同步操作', 'Spoolman sync')), statusTxt, el('div', {class: 'row'}, pingBtn, syncBtn, pushBtn), out);
  return card;
}

export function renderOrcaSnapshotsCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const orca = cat.orca || {};
  const snaps = cat.mode === 'head' ? (cat.snapshots?.head_items || []) : (cat.snapshots?.items || []);
  const card = el('article', {class: 'card stack settings-card'});
  card.append(el('h2', {}, t('OrcaSlicer 插件与装载快照', 'OrcaSlicer plugin and load snapshots')));

  const orcaLabels = {
    airprint: t('空打检测', 'Air-print detection'), quad: t('同料自动续料', 'Auto-refill with matching filament'), noodle: t('炒面检测', 'Spaghetti detection'),
    clean_bed: t('异物/清床检测', 'Bed obstruction check'), led_off: t('打印结束关灯', 'Turn off lights after printing'), replenish: t('原厂断料续打', 'Stock runout recovery'),
  };
  const orcaChecks = {};
  const orcaRow = el('div', {class: 'row'});
  for (const [key, label] of Object.entries(orcaLabels)) {
    if (!(key in orca)) continue;
    const chk = el('input', {type: 'checkbox', checked: Boolean(orca[key])});
    orcaChecks[key] = chk;
    orcaRow.append(el('label', {class: 'u1-check-chip'}, chk, el('span', {}, label)));
  }
  if (Object.keys(orcaChecks).length) {
    const saveOrca = el('button', {type: 'button'}, t('保存切片发送默认项', 'Save slicer send defaults'));
    saveOrca.onclick = async () => {
      saveOrca.disabled = true;
      try {
        const body = Object.fromEntries(Object.entries(orcaChecks).map(([k, c]) => [k, c.checked]));
        await ctx.api('/multiace/api/orca/options', {method: 'POST', body});
        ctx.notice(t('已保存 Orca 发送默认项', 'Orca send defaults saved'));
      } catch (e) { ctx.notice(e.message); }
      finally { saveOrca.disabled = false; }
    };
    card.append(el('div', {class: 'stack'}, el('h3', {}, t('Orca 发送窗口默认开关', 'Default options in the Orca send dialog')), orcaRow, el('div', {class: 'row'}, saveOrca)));
  }

  const snapNameIn = el('input', {type: 'text', placeholder: t('新快照名称（如 PLA-四色常驻）', 'Snapshot name, e.g. Four-color PLA')});
  const saveSnapBtn = el('button', {type: 'button'}, t('保存当前装载为快照', 'Save current loadout'));
  saveSnapBtn.onclick = async () => {
    const name = snapNameIn.value.trim();
    if (!name) { ctx.notice(t('请输入快照名称', 'Enter a snapshot name')); return; }
    saveSnapBtn.disabled = true;
    try {
      await ctx.api('/multiace/api/snapshots', {
        method: 'POST',
        body: {name, mode: cat.mode === 'head' ? 'head' : ''},
      });
      snapNameIn.value = '';
      ctx.notice(t('已保存快照：', 'Snapshot saved: ') + name);
      await helpers.reloadMultiAce?.();
    } catch (e) { ctx.notice(e.message); }
    finally { saveSnapBtn.disabled = false; }
  };

  const snapList = el('div', {class: 'stack'});
  if (!snaps.length) {
    snapList.append(el('p', {class: 'muted'}, t('当前模式下暂无已保存快照。', 'No snapshots saved for this mode.')));
  } else {
    for (const s of snaps) {
      const qs = cat.mode === 'head' ? '?mode=head' : '';
      const applySnap = el('button', {type: 'button'}, t('应用此快照', 'Apply snapshot'));
      applySnap.onclick = async () => {
        try {
          const plan = await ctx.api(`/multiace/api/snapshots/${encodeURIComponent(s.name)}/apply${qs}`, {method: 'POST', body: {}});
          const count = (plan.commands || []).length;
          ctx.notice(count ? t(`快照「${s.name}」规划了 ${count} 条切换命令，可在 MultiACE 面板执行`,
            `Snapshot “${s.name}” is ready to run from the MultiACE panel (${count} filament change commands)`) : t(`当前状态已匹配快照「${s.name}」`, `The current loadout already matches “${s.name}”`));
        } catch (e) { ctx.notice(e.message); }
      };
      const delSnap = el('button', {type: 'button'}, t('删除', 'Delete'));
      delSnap.onclick = async () => {
        if (!(await ctx.confirm(t(`确定删除快照「${s.name}」？`, `Delete the snapshot “${s.name}”?`)))) return;
        try {
          await ctx.api(`/multiace/api/snapshots/${encodeURIComponent(s.name)}${qs}`, {method: 'DELETE'});
          ctx.notice(t('已删除快照：', 'Snapshot deleted: ') + s.name);
          await helpers.reloadMultiAce?.();
        } catch (e) { ctx.notice(e.message); }
      };
      snapList.append(el('div', {class: 'u1-action-item'},
        el('div', {}, el('strong', {}, s.name), s.saved ? el('small', {class: 'muted'}, ' · ' + s.saved) : null),
        el('div', {class: 'row'}, applySnap, delSnap)));
    }
  }
  card.append(el('h3', {}, t('耗材装载快照', 'Filament load snapshots')), el('div', {class: 'row'}, snapNameIn, saveSnapBtn), snapList);
  return card;
}

export function renderMediaExtrasCard(ctx, state) {
  const {el} = ctx;
  const card = el('article', {class: 'card stack settings-card'});
  const camBtn = el('button', {type: 'button'}, t('注册 MultiACE 到 Fluidd 摄像头列表', 'Add the MultiACE feed to Fluidd'));
  const note = el('p', {class: 'muted'});
  camBtn.onclick = async () => {
    camBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/fluidd-camera', {method: 'POST', body: {}});
      note.textContent = r.existed ? t('Fluidd 中已存在 multiACE 摄像头条目（保留原有配置）。', 'The MultiACE camera is already configured in Fluidd.') : t('已在 Fluidd 中新增 multiACE 实时面板摄像头。', 'The live MultiACE feed was added to Fluidd.');
      ctx.notice(note.textContent);
    } catch (e) { note.textContent = e.message; ctx.notice(e.message); }
    finally { camBtn.disabled = false; }
  };
  card.append(el('h2', {}, t('工作台面板与机身屏幕', 'Workbench panel and printer screen')),
    el('div', {class: 'row'}, camBtn),
    note,
    ctx.tile('screen', t('打开机身实体触摸屏镜像', 'Open the live printer screen')));
  return card;
}

export function renderNotifyCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const nf = cat.notify || {url: '', level: 'error'};
  const card = el('article', {class: 'card stack settings-card'});
  const urlIn = el('input', {type: 'url', value: nf.url || '', placeholder: t('https://ntfy.sh/topic 或 Webhook URL', 'https://ntfy.sh/topic or webhook URL')});
  const levelSel = el('select', {'aria-label': t('通知级别', 'Notification level')});
  levelSel.append(
    el('option', {value: 'error', selected: nf.level !== 'warn'}, t('error（仅错误告警）', 'Error (errors only)')),
    el('option', {value: 'warn', selected: nf.level === 'warn'}, t('warn（告警与警告）', 'Warn (errors and warnings)')));
  const saveBtn = el('button', {type: 'button', class: 'primary'}, t('保存通知设置', 'Save notification settings'));
  const testBtn = el('button', {type: 'button'}, t('发送测试通知', 'Send a test notification'));
  const msg = el('p', {class: 'muted u1-wrap'});

  saveBtn.onclick = async () => {
    saveBtn.disabled = true;
    try {
      await ctx.api('/multiace/api/notify-settings', {
        method: 'PUT',
        body: {url: urlIn.value.trim(), level: levelSel.value},
      });
      msg.textContent = t('通知配置已保存。', 'Notification settings saved.');
      ctx.notice(t('已保存推送通知配置', 'Push notification settings saved'));
      await helpers.reloadMultiAce?.();
    } catch (e) { msg.textContent = e.message; ctx.notice(e.message); }
    finally { saveBtn.disabled = false; }
  };
  testBtn.onclick = async () => {
    testBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/notify-settings/test', {method: 'POST', body: {}});
      msg.textContent = r.ok ? t('测试通知发送成功', 'Test notification sent') : (t('测试通知失败：', 'Test notification failed: ') + (r.detail || t('未知错误', 'Unknown error')));
      ctx.notice(msg.textContent);
    } catch (e) { msg.textContent = e.message; ctx.notice(e.message); }
    finally { testBtn.disabled = false; }
  };

  card.append(el('h2', {}, t('推送通知（Webhook / ntfy）', 'Push notifications (Webhook / ntfy)')),
    el('p', {class: 'muted'}, t('打印出错或断料等待人工干预时向指定 Webhook 推送消息。', 'Send a notification to the selected webhook when a print error or filament runout needs attention.')),
    el('div', {class: 'u1-inline-grid'},
      el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('推送地址', 'Webhook URL')), urlIn),
      el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('触发级别', 'Trigger level')), levelSel)),
    el('div', {class: 'row'}, saveBtn, testBtn),
    msg);
  return card;
}

export function renderDebugRawConfigCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  const nodes = [];

  if (cat) {
    const dbgCard = el('article', {class: 'card stack settings-card'});
    const enabled = Boolean(cat.debug_mode?.enabled);
    const toggleBtn = el('button', {type: 'button'}, enabled ? t('关闭持久化调试模式 (/oem/.debug)', 'Disable persistent debug mode (/oem/.debug)') : t('开启持久化调试模式 (/oem/.debug)', 'Enable persistent debug mode (/oem/.debug)'));
    toggleBtn.onclick = async () => {
      const next = !enabled;
      if (!(await ctx.confirm(t(`${next ? '开启' : '关闭'}持久化调试模式？`, `${next ? 'Enable' : 'Disable'} persistent debug mode?`)))) return;
      toggleBtn.disabled = true;
      try {
        await ctx.api(`/multiace/api/debug-mode/${next ? 'enable' : 'disable'}`, {method: 'POST', body: {}});
        ctx.notice(t(`调试模式已${next ? '开启' : '关闭'}`, `Debug mode ${next ? 'enabled' : 'disabled'}`));
        await helpers.reloadMultiAce?.();
      } catch (e) { ctx.notice(e.message); }
      finally { toggleBtn.disabled = false; }
    };
    dbgCard.append(el('div', {class: 'row u1-between'},
      el('div', {}, el('h2', {}, t('调试模式与持久化日志', 'Debug mode and persistent logs')),
        el('p', {class: 'muted'}, t('当前状态：', 'Current status: ') + (enabled ? t('已开启 (/oem/.debug)', 'Enabled (/oem/.debug)') : t('未开启', 'Disabled')))),
      toggleBtn));
    nodes.push(dbgCard);
  }

  const rawDetails = el('details', {class: 'card stack settings-card u1-subcard'},
    el('summary', {}, t('完整 ace.cfg 原始编辑器（含 SHA-1 并发保护）', 'Raw ace.cfg editor (SHA-1 change check)')));
  const area = el('textarea', {rows: 16, spellcheck: false, 'aria-label': t('ace.cfg 原始内容', 'Raw ace.cfg contents')});
  const loadBtn = el('button', {type: 'button'}, t('读取 ace.cfg', 'Load ace.cfg'));
  const saveRawBtn = el('button', {type: 'button', class: 'primary', disabled: true}, t('写入 ace.cfg', 'Save ace.cfg'));
  const rawStatus = el('p', {class: 'muted'});
  let rev = '', baseText = '', crlf = false;

  async function loadRaw() {
    loadBtn.disabled = true;
    try {
      const d = await ctx.api(MULTIACE_CONFIG_URL, {signal: ctx.signal});
      rev = d.sha1 || '';
      crlf = String(d.content || '').includes('\r\n');
      baseText = String(d.content || '').replace(/\r\n/g, '\n');
      area.value = baseText;
      saveRawBtn.disabled = true;
      rawStatus.textContent = rev ? t(`已载入 · SHA-1 ${rev.slice(0, 10)}`, `Loaded · SHA-1 ${rev.slice(0, 10)}`) : t('已载入', 'Loaded');
    } catch (e) {
      rawStatus.textContent = t('读取失败：', 'Load failed: ') + e.message;
    } finally {
      loadBtn.disabled = false;
    }
  }
  area.oninput = () => { saveRawBtn.disabled = !rev || area.value === baseText || !area.value.trim(); };
  loadBtn.onclick = loadRaw;
  saveRawBtn.onclick = async () => {
    if (!rev || area.value === baseText) return;
    if (!(await ctx.confirm(t('保存原始 ace.cfg？部分参数需重启 Klipper 生效。', 'Save ace.cfg? Some settings take effect after Klipper restarts.')))) return;
    const disk = crlf ? area.value.replace(/\n/g, '\r\n') : area.value;
    saveRawBtn.disabled = true;
    try {
      const res = await ctx.api(MULTIACE_CONFIG_URL, {
        method: 'PUT',
        body: {content: disk, base_sha1: rev, restart_klipper: false},
      });
      rev = res.sha1 || rev;
      baseText = area.value;
      state.pendingKlipperRestart = true;
      helpers.updateRestartBanner?.();
      rawStatus.textContent = t('配置已保存并写入备份，请按需重启 Klipper。', 'Configuration saved and backed up. Restart Klipper if needed.');
      ctx.notice(t('ace.cfg 已保存', 'ace.cfg saved'));
    } catch (e) {
      rawStatus.textContent = e.status === 409 ? t('设备上的配置已被修改，请重新读取后再保存。', 'The configuration on the device changed. Reload it before saving.') : (t('保存失败：', 'Save failed: ') + e.message);
      ctx.notice(rawStatus.textContent);
    } finally {
      saveRawBtn.disabled = !rev || area.value === baseText;
    }
  };
  rawDetails.ontoggle = () => { if (rawDetails.open && !rev) loadRaw(); };
  rawDetails.append(area, el('div', {class: 'row'}, loadBtn, saveRawBtn), rawStatus);
  nodes.push(rawDetails);
  return nodes;
}
