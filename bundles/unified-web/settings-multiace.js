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
  ctx.notice(okMsg || (res.messages && res.messages.length ? res.messages.join('；') : 'MultiACE 设置已应用'));
  await helpers.reloadMultiAce?.();
  return res;
}

function effectBadge(el, effect) {
  const isLive = effect === 'live';
  return el('span', {
    class: 'u1-badge ' + (isLive ? 'u1-badge-live' : 'u1-badge-restart'),
  }, isLive ? '实时生效' : '需重启 Klipper');
}

function settingControlRow(ctx, item, state, helpers) {
  const {el} = ctx;
  let currentVal = item.value;
  const saveBtn = el('button', {type: 'button', class: 'primary', disabled: true}, '保存');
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
      if (!Number.isFinite(nextVal)) { ctx.notice('请输入有效的数值'); return; }
      if (item.type === 'int' && !Number.isInteger(nextVal)) { ctx.notice('请输入整数'); return; }
      if (item.min != null && nextVal < item.min) { ctx.notice(`${item.label}不能小于 ${item.min}`); return; }
      if (item.max != null && nextVal > item.max) { ctx.notice(`${item.label}不能大于 ${item.max}`); return; }
    }
    if (item.key === 'wiggle_scheme' && !/^[EA]+$/i.test(String(nextVal))) {
      ctx.notice('摆动序列只能包含字母 E 和 A');
      return;
    }
    if (item.effect === 'restart') {
      const ok = await ctx.confirm(`修改「${item.label}」将写入 ace.cfg，需重启 Klipper 后生效。是否继续？`);
      if (!ok) return;
    }
    saveBtn.disabled = true;
    try {
      await applyMultiAce(ctx, state, helpers, {updates: [{key: item.key, value: nextVal}]});
      currentVal = nextVal;
    } catch (e) {
      ctx.notice(e.status === 409 ? '配置文件已被其他端修改，请刷新后重试' : e.message);
    } finally {
      syncDirty();
    }
  };

  const controlWrap = el('div', {class: 'u1-control-pair'},
    item.type === 'bool'
      ? el('label', {class: 'u1-check-label'}, inputEl, el('span', {}, '启用'))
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
    const det = el('details', {class: 'u1-subcard'}, el('summary', {}, `进阶参数（${adv.length} 项）`));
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
    el('h2', {}, '四喷头路由映射（T0–T3）'),
    el('p', {class: 'muted'}, '按喷头实时切换接入 ACE 料盒、手动直插（TPU）或原厂侧送料器。')));

  const grid = el('div', {class: 'u1-head-grid'});
  for (const h of heads) {
    const currentKind = h.manual ? 'manual' : h.feeder ? 'feeder' : 'ace';
    const kindSel = el('select', {'aria-label': `${h.name} 输入源`});
    for (const [val, lbl] of [['ace', 'ACE 料盒'], ['manual', '手动直插 / TPU'], ['feeder', '原厂侧送料器']]) {
      kindSel.append(el('option', {value: val, selected: currentKind === val}, lbl));
    }
    const aceSel = el('select', {'aria-label': `${h.name} 绑定料盒`});
    for (let i = 0; i < 4; i++) {
      aceSel.append(el('option', {value: String(i), selected: Number(h.ace_index) === i}, `ACE ${i + 1}`));
    }
    aceSel.hidden = kindSel.value !== 'ace';
    kindSel.onchange = () => { aceSel.hidden = kindSel.value !== 'ace'; };

    const applyBtn = el('button', {type: 'button'}, '应用路由');
    applyBtn.onclick = async () => {
      const kind = kindSel.value;
      const aceIdx = Number(aceSel.value);
      const desc = kind === 'ace' ? `ACE ${aceIdx + 1}` : kind === 'manual' ? '手动直插 / TPU' : '原厂侧送料器';
      if (!(await ctx.confirm(`将喷头 ${h.name} 路由改为「${desc}」？`))) return;
      applyBtn.disabled = true;
      try {
        const hw = {head: h.idx, kind};
        if (kind === 'ace') hw.ace = aceIdx;
        await applyMultiAce(ctx, state, helpers, {head_wiring: hw}, `已更新 ${h.name} 路由 → ${desc}`);
      } catch (e) {
        ctx.notice(e.message);
      } finally {
        applyBtn.disabled = false;
      }
    };

    const srcTxt = h.source ? `当前供料：ACE ${Number(h.source.ace_index) + 1} · 槽 ${Number(h.source.slot) + 1}` : '当前未加载料盒槽位';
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
    `后台换料 [ace_bg_swap]${bg.version ? ' · v' + bg.version : ''}${bg.available ? '' : '（未启用模块）'}`);
  det.append(summary);

  const headRow = el('div', {class: 'row'});
  for (let h = 0; h < 4; h++) {
    const chk = el('input', {type: 'checkbox', checked: enabledSet.has(h)});
    chk.onchange = async () => {
      const next = chk.checked;
      if (!(await ctx.confirm(`${next ? '启用' : '关闭'} T${h} 后台预换料？`))) {
        chk.checked = !next;
        return;
      }
      try {
        await applyMultiAce(ctx, state, helpers, {bg_head: {head: h, enabled: next}}, `已${next ? '启用' : '关闭'} T${h} 后台预换料`);
      } catch (e) {
        chk.checked = !next;
        ctx.notice(e.message);
      }
    };
    headRow.append(el('label', {class: 'u1-check-chip'}, chk, el('span', {}, `T${h} 后台换料`)));
  }
  det.append(el('div', {class: 'stack'},
    el('div', {class: 'row u1-title-badges'}, el('h3', {}, '按喷头启用后台预换料'), effectBadge(el, 'live')),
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
    el('summary', {}, `Tipform 塑形配置（当前：${tf.mode === 'custom' ? '自定义表' : '原厂序列'}）`));

  if (!tf.supported) {
    det.append(el('p', {class: 'muted'}, '当前固件未加载 ace_tipform 模块。'), ctx.tile('calibration', '料管长度校准'));
    return det;
  }

  const modeSel = el('select', {'aria-label': 'Tipform 模式'});
  modeSel.append(
    el('option', {value: 'stock', selected: tf.mode !== 'custom'}, 'stock（原厂成尖序列）'),
    el('option', {value: 'custom', selected: tf.mode === 'custom'}, 'custom（自定义材料塑形表）'));

  const tableList = el('div', {class: 'stack'});
  const entries = Object.entries(tf.tables || {});
  if (!entries.length) entries.push(['pla', '']);

  function addTableRow(name = '', spec = '') {
    const nameIn = el('input', {type: 'text', value: name, placeholder: '材料键名，如 pla / petg@ace2k'});
    const specIn = el('input', {type: 'text', value: spec, placeholder: '成尖动作表，留空保存则移除'});
    const delBtn = el('button', {type: 'button'}, '删除');
    const row = el('div', {class: 'u1-tipform-row'}, nameIn, specIn, delBtn);
    delBtn.onclick = () => row.remove();
    tableList.append(row);
  }
  for (const [k, v] of entries) addTableRow(k, v);

  const addBtn = el('button', {type: 'button'}, '新增材料表');
  addBtn.onclick = () => addTableRow('', '');
  const saveBtn = el('button', {type: 'button', class: 'primary'}, '保存 Tipform');
  saveBtn.onclick = async () => {
    const tables = {};
    for (const row of tableList.querySelectorAll('.u1-tipform-row')) {
      const [n, s] = row.querySelectorAll('input');
      const key = n.value.trim();
      const val = s.value.trim();
      if (key && val) tables[key] = val;
    }
    if (!(await ctx.confirm('保存 Tipform 配置并尝试热重载？'))) return;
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
      ctx.notice(res.reloaded ? 'Tipform 已保存并实时重载' : 'Tipform 已写入 ace.cfg，需重启 Klipper 生效');
      await helpers.reloadMultiAce?.();
    } catch (e) {
      ctx.notice(e.message);
    } finally {
      saveBtn.disabled = false;
    }
  };

  det.append(
    el('label', {class: 'stack'}, el('span', {}, '成尖模式'), modeSel),
    el('div', {class: 'stack'}, el('strong', {}, '材料成尖表'), tableList),
    el('div', {class: 'row'}, addBtn, saveBtn),
    ctx.tile('calibration', '料管长度校准'));
  return det;
}

export function renderPerAceDryerCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat || !Array.isArray(cat.aces) || !cat.aces.length) return null;

  const card = el('article', {class: 'card stack settings-card'});
  card.append(el('div', {},
    el('h2', {}, '单台 ACE 自动除湿与空槽旋转'),
    el('p', {class: 'muted'}, '按每台 ACE 独立设置湿度自动触发除湿阈值、烘干温度（安全上限 65 °C）以及空入口持续旋转。')));

  const masters = cat.aces.filter(a => a.has_humidity);

  for (const unit of cat.aces) {
    const ad = unit.auto_dry || {};
    const rawMax = Number(unit.dryer_max_temp);
    const maxTemp = Number.isFinite(rawMax) && rawMax >= 35 ? Math.min(65, Math.floor(rawMax)) : 65;

    const panel = el('div', {class: 'u1-subpanel stack'});
    const statusParts = [unit.model || unit.protocol || '未知型号'];
    if (unit.firmware) statusParts.push('FW ' + unit.firmware);
    const effRh = unit.humidity_effective ?? unit.humidity;
    if (effRh != null) statusParts.push(`湿度 ${effRh}%`);
    panel.append(el('div', {class: 'row u1-between'},
      el('div', {class: 'row u1-title-badges'},
        el('strong', {}, unit.label || `ACE ${unit.idx + 1}`),
        el('span', {class: 'u1-badge ' + (unit.connected ? 'u1-badge-live' : 'u1-badge-muted')}, unit.connected ? '在线' : '离线'),
        unit.auto_dry_running ? el('span', {class: 'u1-badge u1-badge-live'}, '自动除湿中') : null),
      el('small', {class: 'muted'}, statusParts.join(' · '))));

    if (!unit.has_dryer) {
      panel.append(el('p', {class: 'muted'}, '此料盒不带烘干单元。'));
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
    fieldsGrid.append(el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, `目标温度 (35–${maxTemp}°C)`), tempIn));

    if (unit.has_humidity) {
      rhStartIn = el('input', {type: 'number', min: '5', max: '95', step: '1', value: String(ad.rh_start ?? 45)});
      rhEndIn = el('input', {type: 'number', min: '1', max: '94', step: '1', value: String(ad.rh_end ?? 25)});
      fieldsGrid.append(
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '触发湿度 (%)'), rhStartIn),
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '停止湿度 (%)'), rhEndIn));
    } else {
      masterSel = el('select', {'aria-label': `${unit.label} 湿度主控盒`});
      masterSel.append(el('option', {value: '-1', selected: (ad.master ?? -1) < 0}, '不跟随（禁用）'));
      for (const m of masters) {
        masterSel.append(el('option', {value: String(m.idx), selected: Number(ad.master) === m.idx}, m.label || `ACE ${m.idx + 1}`));
      }
      addTimeIn = el('input', {type: 'number', min: '0', max: '600', step: '5', value: String(ad.add_time ?? 0)});
      fieldsGrid.append(
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '跟随湿度主盒'), masterSel),
        el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '续烘时长 (分钟)'), addTimeIn));
    }

    const saveDryBtn = el('button', {type: 'button', class: 'primary'}, '保存自动除湿');
    saveDryBtn.onclick = async () => {
      const tempVal = Number.parseInt(tempIn.value, 10);
      if (!Number.isInteger(tempVal) || tempVal < 35 || tempVal > maxTemp) {
        ctx.notice(`温度范围必须为 35–${maxTemp} °C`);
        return;
      }
      const payload = {ace: unit.idx, enabled: enabledChk.checked, temp: tempVal};
      if (unit.has_humidity) {
        const rs = Number.parseFloat(rhStartIn.value);
        const re = Number.parseFloat(rhEndIn.value);
        if (!Number.isFinite(rs) || !Number.isFinite(re) || rs < 5 || rs > 95 || re < 1 || re > 94 || re >= rs) {
          ctx.notice('湿度阈值无效：停止湿度必须严格小于触发湿度');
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
        await applyMultiAce(ctx, state, helpers, {auto_dry: payload}, `已更新 ${unit.label} 自动除湿`);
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
        if (!(await ctx.confirm(`${unit.label} ${next ? '开启' : '关闭'}空槽烘干旋转？`))) {
          rotChk.checked = !next;
          return;
        }
        try {
          await applyMultiAce(ctx, state, helpers, {dry_rotation: {ace: unit.idx, enabled: next}},
            `已${next ? '开启' : '关闭'} ${unit.label} 空槽烘干旋转`);
        } catch (e) {
          rotChk.checked = !next;
          ctx.notice(e.message);
        }
      };
      rotRow.append(el('label', {class: 'u1-check-label'}, rotChk, el('span', {}, '空槽烘干旋转（空入口持续旋转）')), effectBadge(el, 'live'));
    } else {
      rotRow.append(el('small', {class: 'muted'}, '这台 ACE 的当前固件不支持空槽旋转。标准 ACE 2 Pro 可查看下方的固件选项。'));
    }

    panel.append(
      el('div', {class: 'row u1-between'},
        el('label', {class: 'u1-check-label'}, enabledChk, el('span', {}, '启用自动除湿')),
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
    `当前模式：${sm.mode || 'local'} · 地址：${sm.url || '未配置'} · 自动同步：${sm.auto_sync ? '开启' : '关闭'}`);
  const out = el('p', {class: 'muted u1-wrap'});
  const pingBtn = el('button', {type: 'button'}, '测试连接 (Ping)');
  const syncBtn = el('button', {type: 'button'}, '双向同步');
  const pushBtn = el('button', {type: 'button'}, '推送消耗');

  pingBtn.onclick = async () => {
    pingBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/spoolman/ping');
      out.textContent = r.ok ? `连接成功 · Spoolman v${r.version || '未知'}` : `未连接：${r.reason || '无响应'}`;
    } catch (e) { out.textContent = '探测失败：' + e.message; }
    finally { pingBtn.disabled = false; }
  };
  syncBtn.onclick = async () => {
    syncBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/spoolman/sync', {method: 'POST', body: {pull: true, push: true}});
      out.textContent = '双向同步完成：' + JSON.stringify(r);
      ctx.notice('Spoolman 同步完成');
      await helpers.reloadMultiAce?.();
    } catch (e) { out.textContent = '同步失败：' + e.message; ctx.notice(e.message); }
    finally { syncBtn.disabled = false; }
  };
  pushBtn.onclick = async () => {
    pushBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/spoolman/push', {method: 'POST', body: {}});
      out.textContent = '推送结果：' + JSON.stringify(r);
      ctx.notice('已触发消耗推送');
    } catch (e) { out.textContent = '推送失败：' + e.message; ctx.notice(e.message); }
    finally { pushBtn.disabled = false; }
  };

  card.append(el('h2', {}, 'Spoolman 同步操作'), statusTxt, el('div', {class: 'row'}, pingBtn, syncBtn, pushBtn), out);
  return card;
}

export function renderOrcaSnapshotsCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const orca = cat.orca || {};
  const snaps = cat.mode === 'head' ? (cat.snapshots?.head_items || []) : (cat.snapshots?.items || []);
  const card = el('article', {class: 'card stack settings-card'});
  card.append(el('div', {class: 'row u1-between'},
    el('h2', {}, 'OrcaSlicer 插件与装载快照'),
    el('a', {class: 'u1-pill-link', href: '/multiace/api/orca/plugin', download: 'multiace_orca.py'}, '下载 OrcaSlicer 插件')));

  const orcaLabels = {
    airprint: '空打检测', quad: '同料自动续料', noodle: '炒面检测',
    clean_bed: '异物/清床检测', led_off: '打印结束关灯', replenish: '原厂断料续打',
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
    const saveOrca = el('button', {type: 'button'}, '保存切片发送默认项');
    saveOrca.onclick = async () => {
      saveOrca.disabled = true;
      try {
        const body = Object.fromEntries(Object.entries(orcaChecks).map(([k, c]) => [k, c.checked]));
        await ctx.api('/multiace/api/orca/options', {method: 'POST', body});
        ctx.notice('已保存 Orca 发送默认项');
      } catch (e) { ctx.notice(e.message); }
      finally { saveOrca.disabled = false; }
    };
    card.append(el('div', {class: 'stack'}, el('h3', {}, 'Orca 发送窗口默认开关'), orcaRow, el('div', {class: 'row'}, saveOrca)));
  }

  const snapNameIn = el('input', {type: 'text', placeholder: '新快照名称（如 PLA-四色常驻）'});
  const saveSnapBtn = el('button', {type: 'button'}, '保存当前装载为快照');
  saveSnapBtn.onclick = async () => {
    const name = snapNameIn.value.trim();
    if (!name) { ctx.notice('请输入快照名称'); return; }
    saveSnapBtn.disabled = true;
    try {
      await ctx.api('/multiace/api/snapshots', {
        method: 'POST',
        body: {name, mode: cat.mode === 'head' ? 'head' : ''},
      });
      snapNameIn.value = '';
      ctx.notice('已保存快照：' + name);
      await helpers.reloadMultiAce?.();
    } catch (e) { ctx.notice(e.message); }
    finally { saveSnapBtn.disabled = false; }
  };

  const snapList = el('div', {class: 'stack'});
  if (!snaps.length) {
    snapList.append(el('p', {class: 'muted'}, '当前模式下暂无已保存快照。'));
  } else {
    for (const s of snaps) {
      const qs = cat.mode === 'head' ? '?mode=head' : '';
      const applySnap = el('button', {type: 'button'}, '应用此快照');
      applySnap.onclick = async () => {
        try {
          const plan = await ctx.api(`/multiace/api/snapshots/${encodeURIComponent(s.name)}/apply${qs}`, {method: 'POST', body: {}});
          const count = (plan.commands || []).length;
          ctx.notice(count ? `快照「${s.name}」规划了 ${count} 条切换命令，可在 MultiACE 面板执行` : `当前状态已匹配快照「${s.name}」`);
        } catch (e) { ctx.notice(e.message); }
      };
      const delSnap = el('button', {type: 'button'}, '删除');
      delSnap.onclick = async () => {
        if (!(await ctx.confirm(`确定删除快照「${s.name}」？`))) return;
        try {
          await ctx.api(`/multiace/api/snapshots/${encodeURIComponent(s.name)}${qs}`, {method: 'DELETE'});
          ctx.notice('已删除快照：' + s.name);
          await helpers.reloadMultiAce?.();
        } catch (e) { ctx.notice(e.message); }
      };
      snapList.append(el('div', {class: 'u1-action-item'},
        el('div', {}, el('strong', {}, s.name), s.saved ? el('small', {class: 'muted'}, ' · ' + s.saved) : null),
        el('div', {class: 'row'}, applySnap, delSnap)));
    }
  }
  card.append(el('h3', {}, '耗材装载快照'), el('div', {class: 'row'}, snapNameIn, saveSnapBtn), snapList);
  return card;
}

export function renderMediaExtrasCard(ctx, state) {
  const {el} = ctx;
  const card = el('article', {class: 'card stack settings-card'});
  const camBtn = el('button', {type: 'button'}, '注册 MultiACE 到 Fluidd 摄像头列表');
  const note = el('p', {class: 'muted'});
  camBtn.onclick = async () => {
    camBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/fluidd-camera', {method: 'POST', body: {}});
      note.textContent = r.existed ? 'Fluidd 中已存在 multiACE 摄像头条目（保留原有配置）。' : '已在 Fluidd 中新增 multiACE 实时面板摄像头。';
      ctx.notice(note.textContent);
    } catch (e) { note.textContent = e.message; ctx.notice(e.message); }
    finally { camBtn.disabled = false; }
  };
  card.append(el('h2', {}, '工作台面板与机身屏幕'),
    el('div', {class: 'row'}, camBtn),
    note,
    ctx.tile('screen', '打开机身实体触摸屏镜像'));
  return card;
}

export function renderNotifyCard(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.multiaceCatalog;
  if (!cat) return null;
  const nf = cat.notify || {url: '', level: 'error'};
  const card = el('article', {class: 'card stack settings-card'});
  const urlIn = el('input', {type: 'url', value: nf.url || '', placeholder: 'https://ntfy.sh/topic 或 Webhook URL'});
  const levelSel = el('select', {'aria-label': '通知级别'});
  levelSel.append(
    el('option', {value: 'error', selected: nf.level !== 'warn'}, 'error（仅错误告警）'),
    el('option', {value: 'warn', selected: nf.level === 'warn'}, 'warn（告警与警告）'));
  const saveBtn = el('button', {type: 'button', class: 'primary'}, '保存通知设置');
  const testBtn = el('button', {type: 'button'}, '发送测试通知');
  const msg = el('p', {class: 'muted u1-wrap'});

  saveBtn.onclick = async () => {
    saveBtn.disabled = true;
    try {
      await ctx.api('/multiace/api/notify-settings', {
        method: 'PUT',
        body: {url: urlIn.value.trim(), level: levelSel.value},
      });
      msg.textContent = '通知配置已保存。';
      ctx.notice('已保存推送通知配置');
      await helpers.reloadMultiAce?.();
    } catch (e) { msg.textContent = e.message; ctx.notice(e.message); }
    finally { saveBtn.disabled = false; }
  };
  testBtn.onclick = async () => {
    testBtn.disabled = true;
    try {
      const r = await ctx.api('/multiace/api/notify-settings/test', {method: 'POST', body: {}});
      msg.textContent = r.ok ? '测试通知发送成功' : ('测试通知失败：' + (r.detail || '未知错误'));
      ctx.notice(msg.textContent);
    } catch (e) { msg.textContent = e.message; ctx.notice(e.message); }
    finally { testBtn.disabled = false; }
  };

  card.append(el('h2', {}, '推送通知（Webhook / ntfy）'),
    el('p', {class: 'muted'}, '打印出错或断料等待人工干预时向指定 Webhook 推送消息。'),
    el('div', {class: 'u1-inline-grid'},
      el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '推送地址'), urlIn),
      el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '触发级别'), levelSel)),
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
    const toggleBtn = el('button', {type: 'button'}, enabled ? '关闭持久化调试模式 (/oem/.debug)' : '开启持久化调试模式 (/oem/.debug)');
    toggleBtn.onclick = async () => {
      const next = !enabled;
      if (!(await ctx.confirm(`${next ? '开启' : '关闭'}持久化调试模式？`))) return;
      toggleBtn.disabled = true;
      try {
        await ctx.api(`/multiace/api/debug-mode/${next ? 'enable' : 'disable'}`, {method: 'POST', body: {}});
        ctx.notice(`调试模式已${next ? '开启' : '关闭'}`);
        await helpers.reloadMultiAce?.();
      } catch (e) { ctx.notice(e.message); }
      finally { toggleBtn.disabled = false; }
    };
    dbgCard.append(el('div', {class: 'row u1-between'},
      el('div', {}, el('h2', {}, '调试模式与持久化日志'),
        el('p', {class: 'muted'}, '当前状态：' + (enabled ? '已开启 (/oem/.debug)' : '未开启'))),
      toggleBtn));
    nodes.push(dbgCard);
  }

  const rawDetails = el('details', {class: 'card stack settings-card u1-subcard'},
    el('summary', {}, '完整 ace.cfg 原始编辑器（含 SHA-1 并发保护）'));
  const area = el('textarea', {rows: 16, spellcheck: false, 'aria-label': 'ace.cfg 原始内容'});
  const loadBtn = el('button', {type: 'button'}, '读取 ace.cfg');
  const saveRawBtn = el('button', {type: 'button', class: 'primary', disabled: true}, '写入 ace.cfg');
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
      rawStatus.textContent = rev ? `已载入 · SHA-1 ${rev.slice(0, 10)}` : '已载入';
    } catch (e) {
      rawStatus.textContent = '读取失败：' + e.message;
    } finally {
      loadBtn.disabled = false;
    }
  }
  area.oninput = () => { saveRawBtn.disabled = !rev || area.value === baseText || !area.value.trim(); };
  loadBtn.onclick = loadRaw;
  saveRawBtn.onclick = async () => {
    if (!rev || area.value === baseText) return;
    if (!(await ctx.confirm('保存原始 ace.cfg？部分参数需重启 Klipper 生效。'))) return;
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
      rawStatus.textContent = '配置已保存并写入备份，请按需重启 Klipper。';
      ctx.notice('ace.cfg 已保存');
    } catch (e) {
      rawStatus.textContent = e.status === 409 ? '设备上的配置已被修改，请重新读取后再保存。' : ('保存失败：' + e.message);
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
