import { t } from './i18n.js';
const API = '/multiace/api';
const taskLabels = {
  queued: t('排队中', "Queued"), sampling: t('检查料路', "Checking filament path"), head_running: t('喷头操作中', "Toolhead operation in progress"),
  native: t('正在退出 ACE', "Ejecting from ACE"), stopping: t('正在停止', "Stopping"), awaiting_parking: t('需要检查停泊位置', "Check parking position"),
  recovery: t('需要恢复', "Recovery needed"), complete: t('完成', "Complete"), cancelled: t('已取消', "Canceled"), rejected: t('未执行', "Skipped"), failed: t('失败', "Failed"),
  head_load: t('装入喷头', "Load into toolhead"), head_unload: t('从喷头退回 ACE', "Retract from toolhead to ACE"), inspect_parked: t('需检查独立支管', "Check individual feed tube"),
};
const actionLabels = {load: t('装入喷头', "Load into toolhead"), unload: t('退回 ACE', "Retract to ACE"), eject: t('退出 ACE', "Eject from ACE")};
const terminal = new Set(['complete', 'cancelled', 'rejected', 'failed']);
const slotStates = {empty: t('空槽', "Empty"), ready: t('有料', "Filament present"), unknown: t('状态未知', "Status unknown"), nosensor: t('无检测', "No sensor"), loading: t('进料中', "Loading"), unloading: t('退料中', "Retracting"), feeding: t('送料中', "Feeding"), assist: t('辅助送料', "Assisting feed"), error: t('异常', "Error")};
const validIndex = value => Number.isInteger(value) && value >= 0 && value < 4;
const key = (ace, slot) => ace + '_' + slot;
const target = (ace, slot) => 'ACE ' + (ace + 1) + t(' · 槽 ', " · Slot ") + (slot + 1);
const hex = value => /^#[0-9a-f]{6}$/i.test(value || '');
const available = unit => unit?.connected === true && !unit.unit_removed;
const nativeUnit = unit => available(unit) && unit.protocol?.toLowerCase() === 'ace2k' && unit.unit_key?.startsWith('uid:');

function node(tag, text, cls) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}

function button(label, handler, disabled = false, cls = '') {
  const b = node('button', label, cls);
  b.type = 'button';
  b.disabled = disabled;
  b.addEventListener('click', handler);
  return b;
}

function field(label, input) {
  const wrap = node('label', label, 'mat-field');
  wrap.append(input);
  return wrap;
}

export function mountMaterial(ctx) {
  const page = node('section', null, 'u1-material');
  const styles = node('style');
  styles.textContent = `
    .u1-material {display:grid;gap:1rem;min-width:0;container-type:inline-size}
    .u1-material [hidden] {display:none!important}
    .u1-material .mat-line,.u1-material .mat-actions {display:flex;flex-wrap:wrap;align-items:center;gap:.55rem}
    .u1-material .mat-line {justify-content:space-between}
    .u1-material h2,.u1-material h3,.u1-material p {margin:0}
    .u1-material .mat-grid {display:grid;grid-template-columns:minmax(0,1fr);gap:.85rem}
    @container (min-width:500px) {.u1-material .mat-grid {grid-template-columns:repeat(2,minmax(0,1fr))}}
    @container (min-width:920px) {.u1-material .mat-grid {grid-template-columns:repeat(4,minmax(0,1fr))}}
    .u1-material .mat-unit,.u1-material .mat-box {display:grid;align-content:start;gap:.8rem;min-width:0}
    .u1-material .mat-slots {display:grid;grid-template-columns:1fr 1fr;gap:.45rem}
    .u1-material .mat-slot {background:var(--panel,#fff);color:inherit;text-align:left;display:grid;gap:.25rem;min-width:0;padding:.65rem;border:1px solid #c8c9c5;border-radius:.65rem;overflow-wrap:anywhere}
    .u1-material .mat-slot[aria-pressed=true] {border-color:#967300;box-shadow:inset 0 0 0 1px #967300;background:#fff6cb;color:#282617}
    .u1-material .mat-slot:disabled {opacity:.62}
    .u1-material .mat-chip {display:inline-block;width:.85em;height:.85em;border:1px solid #999;border-radius:50%;margin-right:.4rem}
    .u1-material .mat-field {display:grid;gap:.2rem;min-width:0}
    .u1-material input[type=color] {width:4.4rem;height:2.5rem;padding:.15rem}
    .u1-material .mat-task {border-top:1px solid #d4d3cd;padding-top:.55rem;overflow-wrap:anywhere}
    .u1-material .mat-message {white-space:pre-line;overflow-wrap:anywhere}
    .u1-material .mat-badges {display:flex;flex-wrap:wrap;gap:.35rem;align-items:center}
    .u1-material .mat-badge {display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;background:#efefe9;color:#4a4c40}
    .u1-material .mat-badge[data-tone=active] {background:#fff1bf;color:#6b4b00}
    .u1-material .mat-badge[data-tone=cool] {background:#e2f0f6;color:#1b5571}
    .u1-material .mat-badge[data-tone=auto] {background:#eaf2dc;color:#34591f}
    .u1-material .mat-badge[data-tone=fault] {background:#f8e5de;color:#9e3020}
    .u1-material .mat-toggle {display:inline-flex;align-items:center;gap:.45rem;font-size:14px;cursor:pointer}
  `;
  const head = node('div', null, 'mat-line');
  head.append(node('h2', t('料盒与料槽', "ACE units and slots")), button(t('MultiACE 完整面板', "Full MultiACE panel"), () => ctx.open('multiace')));
  const status = node('p', t('正在读取料盒…', "Reading ACE status…"), 'muted mat-message');
  const grid = node('div', null, 'mat-grid');
  const tools = node('div', null, 'card mat-box');
  const editor = node('div', null, 'card mat-box');
  const dryerBox = node('div', null, 'card mat-box');
  dryerBox.hidden = true;
  const tasksBox = node('div', null, 'card mat-box');
  editor.hidden = true;
  tasksBox.hidden = true;
  page.append(styles, head, status, grid, tools, editor, dryerBox, tasksBox);
  ctx.root.replaceChildren(page);

  let alive = true;
  let model = null;
  let actionBusy = false;
  let polling = false;
  let taskData = [];
  let taskError = '';
  let edit = null;
  let dryUnit = null;
  let materials = [];
  let error = '';
  let lastPaint = '';
  let lastBatch = '';
  const selected = new Map();
  const catalogUnits = new Map();
  const readBatch = () => { try { return sessionStorage.getItem('u1.material.batch') || ''; } catch { return ''; } };
  lastBatch = readBatch();
  const request = (path, body) => ctx.api(API + '/' + path, body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  const batch = (operation, body) => request('material/batch/' + operation, body);
  const notify = msg => { if (alive) ctx.notice(msg); };
  const units = () => (model?.aces || []).filter(unit => validIndex(unit.idx));
  const findUnit = idx => units().find(unit => unit.idx === idx);
  const findSlot = (unit, idx) => unit?.slots?.find(s => s.idx === idx);
  const at = entry => available(findUnit(entry.ace)) && findUnit(entry.ace).unit_key === entry.serial;
  const heading = (unit, slot) => (model?.toolheads || []).find(h =>
    h.ace === unit.idx && h.slot === slot.idx && h.head_source_known && !h.load_failed && h.filament_at_extruder === true);
  const unitMeta = unit => catalogUnits.get(unit?.idx) || {};
  const dryerMaxTemp = unit => {
    const raw = Number(unit?.dryer_max_temp ?? unitMeta(unit).dryer_max_temp);
    return Number.isFinite(raw) && raw >= 35 ? Math.min(65, Math.floor(raw)) : 65;
  };
  const dryRotationSupported = unit => Boolean(unit?.dry_rotation_supported ?? unitMeta(unit).dry_rotation_supported);
  const dryRotationEnabled = unit => Boolean(unit?.dry_rotation_enabled ?? unitMeta(unit).dry_rotation_enabled);
  const formatRemain = seconds => {
    const s = Number(seconds);
    if (!Number.isFinite(s) || s <= 0) return '';
    const minutes = Math.max(1, Math.round(s / 60));
    return t(`剩余 ${minutes} 分钟`, `${minutes} min left`);
  };
  function describeDryer(unit) {
    const dryer = unit?.dryer || {};
    const rawStatus = String(dryer.status || '').trim().toLowerCase();
    const rawState = String(dryer.state || '').trim().toLowerCase();
    const fault = String(dryer.fault || '').trim();
    const badges = [];
    if (fault || rawState === 'fault' || ['ptc_error', 'ntc_error', 'error', 'fault'].includes(rawStatus)) {
      badges.push({tone: 'fault', text: fault ? t('烘干故障：', "Dryer fault: ") + fault : t('烘干故障', "Dryer fault")});
    } else if (rawState === 'cooling' || rawState === 'cooldown' || rawStatus === 'cooling' || rawStatus === 'cooldown') {
      badges.push({tone: 'cool', text: t('正在冷却', "Cooling")});
    } else if (['drying', 'warming', 'heating', 'starting', 'keeping', 'stopping', 'venting'].includes(rawState) ||
        (rawStatus && !['stop', 'idle', ''].includes(rawStatus))) {
      const targetTemp = Number(dryer.target_temp);
      const remain = formatRemain(dryer.remain_time);
      const parts = [t('烘干中', "Drying")];
      if (Number.isFinite(targetTemp) && targetTemp > 0) parts.push(Math.round(targetTemp) + ' °C');
      if (remain) parts.push(remain);
      badges.push({tone: 'active', text: parts.join(' · ')});
    }
    if (unit?.auto_dry_running) {
      badges.push({tone: 'auto', text: t('自动除湿中', "Auto dehumidifying")});
    } else if (unit?.auto_dry?.enabled) {
      badges.push({tone: 'auto', text: t('自动除湿已开', "Auto dehumidification on")});
    }
    return badges;
  }

  function paint(force = false) {
    if (!alive) return;
    const fingerprint = JSON.stringify([model?.mode, model?.printer_state, units().map(unit =>
      [unit.idx, unit.connected, unit.unit_removed, unit.unit_key, unit.unit_name, unit.protocol, unit.has_dryer,
       unit.dryer?.status, unit.dryer?.state, unit.dryer?.target_temp, unit.dryer?.remain_time, unit.dryer?.fault,
       unit.auto_dry?.enabled, unit.auto_dry_running, unit.dryer_max_temp, unit.dry_rotation_supported, unit.dry_rotation_enabled,
       unit.temp, unit.humidity, unit.slots?.map(s => [s.idx,s.material,s.color,s.state,s.uid])]), model?.toolheads?.map(h =>
      [h.idx,h.ace,h.slot,h.head_source_known,h.load_failed,h.filament_at_extruder]),
      [...selected], actionBusy, error, catalogUnits.size]);
    if (!force && fingerprint === lastPaint) return;
    lastPaint = fingerprint;
    status.textContent = error || (model ? (t('在线料盒 ', "Online units ") + units().filter(available).length + ' / ' + units().length +
      (model.mode === 'multi' ? t(' · Multi 模式', " · Multi mode") : ' · ' + String(model.mode || t('未知', "Unknown")) + t(' 模式', " mode"))) : t('正在读取料盒…', "Reading ACE status…"));
    grid.replaceChildren(...units().map(unit => {
      const card = node('section', null, 'card mat-unit');
      const title = node('div', null, 'mat-line');
      title.append(node('h3', 'ACE ' + (unit.idx + 1) + (unit.unit_name ? ' · ' + unit.unit_name : '')),
        node('small', available(unit) ? t('在线', "Online") : t('离线', "Offline"), 'muted'));
      const slots = node('div', null, 'mat-slots');
      for (const slot of unit.slots || []) {
        if (!validIndex(slot.idx)) continue;
        const id = key(unit.idx, slot.idx);
        const entry = {ace: unit.idx, slot: slot.idx, serial: unit.unit_key};
        const pick = button('', () => {
          if (selected.has(id)) selected.delete(id);
          else selected.set(id, entry);
          resetEditor();
          paint(true);
        }, actionBusy || !!error || !available(unit), 'mat-slot');
        pick.setAttribute('aria-pressed', String(selected.has(id)));
        const identity = node('strong');
        const chip = node('span', '', 'mat-chip');
        if (hex(slot.color)) chip.style.backgroundColor = slot.color;
        const source = heading(unit, slot);
        identity.append(chip, document.createTextNode(slot.material || t('未标记', "Unlabeled")));
        pick.append(node('small', t('槽 ', "Slot ") + (slot.idx + 1)), identity, node('small',
          source ? (t('供料 → 喷头 ', "Feeds toolhead ") + (source.idx + 1)) : slotStates[slot.state] || t('状态未知', "Status unknown"), 'muted'));
        slots.append(pick);
      }
      card.append(title, slots);
      if (unit.has_dryer) {
        const foot = node('div',null,'mat-line');
        const readings = [Number.isFinite(unit.temp) ? unit.temp + ' °C' : '',
          Number.isFinite(unit.humidity) ? unit.humidity + '% RH' : ''].filter(Boolean);
        const badges = describeDryer(unit);
        const info = node('div', null, 'mat-badges');
        if (readings.length) info.append(node('small', readings.join(' · '), 'muted'));
        for (const badge of badges) {
          const tag = node('span', badge.text, 'mat-badge');
          tag.dataset.tone = badge.tone;
          info.append(tag);
        }
        foot.append(info, button(t('烘干', "Drying"),() => showDryer(unit),actionBusy || !available(unit) || !!error));
        card.append(foot);
      }
      return card;
    }));
    const rows = [...selected.values()];
    const active = rows.every(s => nativeUnit(findUnit(s.ace)) && at(s));
    const busy = actionBusy || !!error;
    const operates = !busy && model?.mode === 'multi' && !['printing','paused','busy'].includes(model?.printer_state) && rows.length && active;
    const row = node('div', null, 'mat-actions');
    for (const [action, label] of Object.entries(actionLabels)) {
      row.append(button(label, () => perform(() => begin(action, rows)),
        !operates || (action === 'load' && new Set(rows.map(s => s.slot)).size !== rows.length),
        action === 'load' ? 'primary' : ''));
    }
    row.append(button(t('编辑耗材', "Edit filament"), () => showEditor(rows[0]), busy || rows.length !== 1),
      button(t('清除选择', "Clear selection"), () => { selected.clear(); resetEditor(); paint(true); }, actionBusy || !rows.length));
    tools.replaceChildren(node('strong', rows.length ? t(`已选 ${rows.length} 槽`, `${rows.length} selected`) : t('选择要操作的料槽', "Select a slot")), row);
    if (rows.length > 1 && new Set(rows.map(s => s.slot)).size < rows.length && model?.mode === 'multi') {
      tools.append(node('small', t('装入喷头时，同一喷头每次只能选择一个料槽。', "Select one slot per toolhead when loading filament."), 'muted'));
    }
    if (edit && (!model || !at(edit) || !selected.has(key(edit.ace,edit.slot)))) resetEditor();
    if (edit) editor.querySelectorAll('button,input').forEach(el => { el.disabled = busy; });
    if (dryUnit && (!model || !at(dryUnit))) closeDryer();
    if (dryUnit) dryerBox.querySelectorAll('button,input').forEach(el => { el.disabled = busy; });
  }

  function closeDryer() {
    dryUnit = null;
    dryerBox.hidden = true;
    dryerBox.replaceChildren();
  }

  function showDryer(unit) {
    const entry = {ace:unit.idx,serial:unit.unit_key};
    dryUnit = entry;
    const maxTemp = dryerMaxTemp(unit);
    const defaultTemp = Math.min(maxTemp, Math.max(35, Math.round(Number(unit.auto_dry?.temp || 50))));
    const minutes = node('input');
    Object.assign(minutes,{type:'number',min:'1',max:'600',step:'1',required:true,value:'240'});
    const degrees = node('input');
    Object.assign(degrees,{type:'number',min:'35',max:String(maxTemp),step:'1',required:true,value:String(defaultTemp)});
    const statusRow = node('div', null, 'mat-badges');
    for (const badge of describeDryer(unit)) {
      const tag = node('span', badge.text, 'mat-badge');
      tag.dataset.tone = badge.tone;
      statusRow.append(tag);
    }
    const row = node('div',null,'mat-actions');
    const control = async start => {
      if (start && (![minutes,degrees].every(input => Number.isInteger(input.valueAsNumber) && input.valueAsNumber >= Number(input.min) && input.valueAsNumber <= Number(input.max)))) {
        throw Error(t(`温度范围 35–${maxTemp} °C，时长范围 1–600 分钟`, `Enter 35–${maxTemp} °C and 1–600 minutes.`));
      }
      const args = {ACE:entry.ace};
      if (start) Object.assign(args,{TEMP:degrees.valueAsNumber,DURATION:minutes.valueAsNumber});
      const action = start ? t(`开始 ${args.TEMP} °C 烘干，持续 ${args.DURATION} 分钟`, `start drying at ${args.TEMP} °C for ${args.DURATION} min`) : t('停止烘干', "Stop drying");
      if (!await ctx.confirm(t(`ACE ${entry.ace + 1} ${action}？`, `ACE ${entry.ace + 1}: ${action}?`)) || !alive) return;
      if (!at(entry) || dryUnit !== entry) throw Error(t('料盒身份已改变，请重新选择', "The ACE unit has changed. Select it again."));
      await request('macro',{name:start ? 'ACE_DRY' : 'ACE_STOP_DRYING',args});
      notify(t('已提交烘干指令，请核对料盒状态', "Drying command submitted. Check the ACE status."));
      closeDryer();
    };
    row.append(field(t(`温度（35–${maxTemp} °C）`, `Temperature (35–${maxTemp} °C)`),degrees),field(t('时长（分钟）', "Duration (min)"),minutes),
      button(t('开始烘干', "Start drying"),() => perform(() => control(true)),false,'primary'),
      button(t('停止烘干', "Stop drying"),() => perform(() => control(false))),button(t('收起', "Close"),closeDryer));
    const extras = [];
    if (dryRotationSupported(unit)) {
      const toggle = node('input');
      toggle.type = 'checkbox';
      toggle.checked = dryRotationEnabled(unit);
      toggle.addEventListener('change', () => {
        const next = toggle.checked;
        perform(async () => {
          const confirmed = await ctx.confirm(t(`ACE ${entry.ace + 1} ${next ? '开启' : '关闭'}空槽烘干旋转？`, `${next ? 'Enable' : 'Disable'} empty-slot rotation on ACE ${entry.ace + 1}?`));
          if (!confirmed || !alive) {
            toggle.checked = !next;
            return;
          }
          if (!at(entry) || dryUnit !== entry) throw Error(t('料盒身份已改变，请重新选择', "The ACE unit has changed. Select it again."));
          try {
            await request('macro', {name: 'ACE_SET_DRY_ROTATION', args: {ACE: entry.ace, ENABLE: next ? 1 : 0}});
            const meta = catalogUnits.get(entry.ace);
            if (meta) meta.dry_rotation_enabled = next;
            if (unit) unit.dry_rotation_enabled = next;
            notify(t(`已${next ? '开启' : '关闭'} ACE ${entry.ace + 1} 空槽烘干旋转`, `Empty-slot rotation ${next ? 'enabled' : 'disabled'} on ACE ${entry.ace + 1}.`));
          } catch (err) {
            toggle.checked = !next;
            throw err;
          }
        });
      });
      const label = node('label', null, 'mat-toggle');
      label.append(toggle, document.createTextNode(t('空槽烘干旋转（空入口持续旋转烘干）', "Rotate empty slots while drying (continuous rotation when the inlet is empty)")));
      extras.push(label);
    } else {
      extras.push(node('small', t('当前下位机固件不支持空槽旋转（可在设置 → 烘干与 ACE 硬件查看 -r2 构建）', "This ACE firmware does not support empty-slot rotation. See the -r2 build under Settings → Drying and ACE hardware."), 'muted'));
    }
    dryerBox.replaceChildren(node('h3','ACE ' + (entry.ace+1) + t(' 烘干', " drying")), ...(statusRow.childNodes.length ? [statusRow] : []), row, ...extras);
    dryerBox.hidden = false;
    degrees.focus();
  }

  function resetEditor() {
    edit = null;
    editor.replaceChildren();
    editor.hidden = true;
  }

  function showEditor(entry) {
    const unit = findUnit(entry.ace);
    const slot = findSlot(unit,entry.slot);
    if (!slot || !at(entry)) return;
    edit = entry;
    const mat = node('input');
    mat.value = slot.material || '';
    mat.setAttribute('list','u1-material-list');
    const list = node('datalist');
    list.id = 'u1-material-list';
    materials.forEach(item => { const o = node('option'); o.value = item; list.append(o); });
    const color = node('input');
    color.type = 'color';
    const initialColor = hex(slot.color) ? slot.color.toUpperCase() : '';
    color.value = initialColor || '#808080';
    let colorEdited = false;
    color.addEventListener('input', () => { colorEdited = true; });
    const row = node('div',null,'mat-actions');
    const save = button(t('保存耗材', "Save filament"), () => perform(async () => {
      if (!at(entry) || edit !== entry) throw Error(t('料盒已切换，请重新选择', "The selected ACE unit has changed. Select it again."));
      const payload = {ace:entry.ace, slot:entry.slot};
      if (mat.value.trim() !== (slot.material || '')) payload.material = mat.value.trim();
      if (colorEdited) payload.color = color.value.toUpperCase();
      if (Object.keys(payload).length === 2) { resetEditor(); return; }
      const saved = await request('slot-override/sync',payload);
      const actual = saved?.override;
      if (!saved?.ok || actual?.ace !== entry.ace || actual?.slot !== entry.slot ||
          (payload.material !== undefined && actual.material !== payload.material) ||
          (payload.color && String(actual.color).toUpperCase() !== payload.color)) throw Error(t('服务未确认保存，请刷新料槽', "Save not confirmed. Refresh the slot."));
      resetEditor();
      notify(t('已保存 ', "Saved ") + target(entry.ace,entry.slot));
    }), false, 'primary');
    row.append(field(t('材料', "Material"),mat),list,field(t('颜色', "Color"),color),save,button(t('取消', "Cancel"),resetEditor));
    editor.hidden = false;
    editor.replaceChildren(node('h3',target(entry.ace,entry.slot)),row);
    if (slot.uid) editor.append(node('small', t('标签 UID ', "Tag UID ") + slot.uid, 'muted'));
    if (unit.tag_read === true) editor.append(button(t('读取 RFID', "Read RFID"), () => perform(async () => {
      if (!await ctx.confirm(t(`读取 ${target(entry.ace,entry.slot)} 的 RFID？该料槽可能会短距离转动。`, `Read RFID for ${target(entry.ace,entry.slot)}? The slot may turn briefly.`)) || !alive) return;
      if (!at(entry)) throw Error(t('料盒身份已改变', "The ACE unit has changed"));
      await request('macro', {name:'ACE_TAG_READ', args:{ACE:entry.ace,SLOT:entry.slot}});
      notify(t('已提交 RFID 读取，请以设备返回的标签为准', "RFID read requested. Check the tag reported by the device."));
      resetEditor();
    })));
    mat.focus();
  }

  async function begin(action, rows, continuingBatch = '') {
    const preview = continuingBatch ? await batch('parking_preview',{batch:continuingBatch})
      : await batch('preview',{action,slots:rows});
    if (!alive) return;
    if (!Array.isArray(preview.slots)) throw Error(t('未收到设备的料槽预检结果', "Slot preflight results were not returned."));
    const lines = preview.slots.map(s => target(s.ace,s.slot) + t('：', ": ") + (s.detail || taskLabels[s.state] || s.state));
    if (!preview.ticket) throw Error(lines.join('\n') || t('当前没有可执行的料槽', "No slots are eligible for this operation."));
    const physical = preview.needs_parking_confirmation === true;
    const prompt = [actionLabels[action],...lines,
      physical ? t('请到机器旁逐一检查标为“需检查独立支管”的耗材。确认尖端都已离开公共料管，位于各自的独立支管后，再确认执行。', "Check each slot marked “Check individual feed tube” at the printer. Confirm that every filament tip has cleared the shared tube and is parked in its own tube before proceeding.") : t('确认执行上述可用料槽？', "Run this operation on the eligible slots listed above?")];
    if (!await ctx.confirm(prompt.join('\n')) || !alive) return;
    const accepted = await batch('start',{ticket:preview.ticket,confirm_parked:physical});
    if (!accepted.batch || !Array.isArray(accepted.tasks) || !accepted.tasks.length) throw Error(t('设备未确认受理，请检查任务记录', "The printer did not accept the operation. Check the task log."));
    lastBatch = accepted.batch;
    try { sessionStorage.setItem('u1.material.batch',lastBatch); } catch {}
    selected.clear();
    resetEditor();
    notify(t(`已受理 ${accepted.tasks.length} 个料槽，请查看各槽任务状态`, `Accepted ${accepted.tasks.length} slot requests. Check each slot’s task status.`));
  }

  function paintTasks() {
    if (!alive) return;
    const rows = [...taskData.filter(t => !terminal.has(t.state)),...taskData.filter(t => terminal.has(t.state)).slice(-16).reverse()];
    tasksBox.hidden = !rows.length && !taskError;
    tasksBox.replaceChildren(node('h3',t('料槽任务', "Slot tasks")));
    if (taskError) tasksBox.append(node('p',taskError,'mat-message'));
    const parkingBatches = new Set();
    for (const task of rows) {
      if (!validIndex(task.ace) || !validIndex(task.slot)) continue;
      const row = node('div',null,'mat-task mat-line');
      row.append(node('span',target(task.ace,task.slot) + ' · ' + (actionLabels[task.action] || task.action) + ' · ' +
        (taskLabels[task.state] || task.state)));
      if (task.detail) row.append(node('small',task.detail, 'muted'));
      if (!terminal.has(task.state) && task.cancel_mode && task.cancel_mode !== 'none' && task.state !== 'stopping') {
        row.append(button(t('停止此槽', "Stop this slot"),() => perform(async () => {
          if (!await ctx.confirm(t(`停止 ${target(task.ace,task.slot)} 的此项任务？`, `Stop this task for ${target(task.ace,task.slot)}?`)) || !alive) return;
          const result = await batch('stop',{task:task.id});
          if (!result.accepted) throw Error(t('停止未受理，请核对当前任务状态', "Stop request not accepted. Check the task status."));
          notify(result.state === 'after_head' ? t('将在当前喷头操作结束时停止', "Stopping after the current toolhead operation") : t('已受理停止请求', "Stop request accepted"));
        }), actionBusy || !!taskError));
      }
      if (task.state === 'awaiting_parking') parkingBatches.add(task.batch);
      tasksBox.append(row);
    }
    for (const id of parkingBatches) {
      const bays = rows.filter(t => t.batch === id && t.state === 'awaiting_parking').map(t => target(t.ace,t.slot));
      tasksBox.append(button(t('检查停泊 · ', "Check parking · ") + bays.join(t('、', ", ")), () => perform(() => begin('eject', [], id)),actionBusy || !!taskError));
    }
  }

  async function readTasks() {
    try {
      const data = await ctx.api('/printer/objects/query?ace=material_batch_tasks');
      const tasks = data?.result?.status?.ace?.material_batch_tasks;
      if (Array.isArray(tasks)) return tasks;
    } catch (err) { if (!lastBatch) throw err; }
    if (!lastBatch) throw Error(t('任务状态未知', "Task status unknown"));
    const data = await batch('status',{batch:lastBatch});
    if (!Array.isArray(data.tasks)) throw Error(t('任务状态未知', "Task status unknown"));
    return data.tasks;
  }

  async function refresh() {
    if (polling || !alive) return;
    polling = true;
    try {
      const [state, tasks] = await Promise.allSettled([request('state'),readTasks()]);
      if (!alive) return;
      if (state.status === 'fulfilled' && Array.isArray(state.value?.aces) && !state.value?.mock) {
        model = state.value;
        error = '';
        for (const [id,entry] of selected) if (!at(entry) || !findSlot(findUnit(entry.ace),entry.slot)) selected.delete(id);
      } else {
        model = null;
        error = state.status === 'rejected' ? t('耗材状态读取失败：', "Could not read filament status: ") + state.reason.message :
          t('未取得打印机的实时耗材状态', "No current filament status was returned.");
        selected.clear();
      }
      const changed = tasks.status === 'fulfilled' ? JSON.stringify(tasks.value) !== JSON.stringify(taskData) || taskError : true;
      if (tasks.status === 'fulfilled') { taskData = tasks.value; taskError = ''; }
      else { taskError = t('任务状态读取失败：', "Could not read task status: ") + tasks.reason.message; }
      paint();
      if (changed) paintTasks();
    } finally { polling = false; }
  }

  async function perform(run) {
    if (actionBusy || !alive) return;
    actionBusy = true;
    paint(true);
    paintTasks();
    try { await run(); }
    catch (err) { notify(err.message || String(err)); }
    finally {
      actionBusy = false;
      if (alive) { paint(true); paintTasks(); await refresh(); }
    }
  }

  request('materials').then(data => { if (alive && Array.isArray(data.materials)) materials = data.materials; }).catch(() => {});
  ctx.api(API + '/settings/catalog', {signal: ctx.signal}).then(cat => {
    if (!alive || !Array.isArray(cat?.aces)) return;
    for (const a of cat.aces) if (validIndex(a?.idx)) catalogUnits.set(a.idx, a);
    paint();
  }).catch(() => {});
  paint();
  refresh();
  const timer = setInterval(() => { if (!document.hidden) refresh(); }, 2500);
  ctx.onCleanup(() => { alive = false; clearInterval(timer); });
}
