import { t } from './i18n.js';

export const PAXX_SETTINGS_URL = '/u1/device/firmware/settings';
export const SYSTEM_OVERVIEW_URL = '/u1/device/system/overview';
export const SYSTEM_ACTIONS_URL = '/u1/device/system/actions';
export const FIRMWARE_FILES_URL = '/u1/device/firmware/files';
export const FIRMWARE_STATUS_URL = '/u1/device/firmware/status';
export const FIRMWARE_PREPARE_URL = '/u1/device/firmware/prepare';
export const FIRMWARE_START_URL = '/u1/device/firmware/start';

function formatBytes(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n <= 0) return '0 B';
  if (n >= 1024 * 1024 * 1024) return (n / (1024 * 1024 * 1024)).toFixed(2) + ' GB';
  if (n >= 1024 * 1024) return (n / (1024 * 1024)).toFixed(1) + ' MB';
  if (n >= 1024) return (n / 1024).toFixed(1) + ' KB';
  return n + ' B';
}

export function renderPaxxGroupCard(ctx, group, items, opts = {}) {
  const {el} = ctx;
  const {expanded, query = '', onBusyChange, onReload, defaultOpen = false} = opts;
  const isOpen = Boolean(query) || defaultOpen || Boolean(expanded?.has(group.id));
  const details = el('details', {class: 'settings-group', open: isOpen}, el('summary', {}, group.label));
  details.ontoggle = () => {
    if (!query && expanded) {
      if (details.open) expanded.add(group.id);
      else expanded.delete(group.id);
    }
  };
  for (const item of items) {
    details.append(paxxSettingRow(ctx, item, {onBusyChange, onReload}));
  }
  return details;
}

function paxxSettingRow(ctx, item, {onBusyChange, onReload}) {
  const {el} = ctx;
  const options = item.options || [];
  const select = el('select', {'aria-label': item.label});
  if (!options.some(x => x.value === item.current)) {
    select.append(el('option', {value: '', selected: true, disabled: true}, t('当前值未知', 'Current value unknown')));
  }
  for (const opt of options.filter(x => !x.hidden || x.value === item.current)) {
    select.append(el('option', {value: opt.value, selected: opt.value === item.current, disabled: !!opt.hidden}, opt.label));
  }
  const extra = el('div', {class: 'settings-fields'});
  const apply = el('button', {type: 'submit', class: 'primary', hidden: true}, t('应用', 'Apply'));
  const form = el('form', {class: 'settings-fields'}, select, extra, apply);
  select.onchange = () => {
    extra.replaceChildren();
    const opt = options.find(x => x.value === select.value);
    apply.hidden = !opt || opt.value === item.current;
    if (!opt || apply.hidden) return;
    for (const field of opt.inputs || []) {
      const input = el('input', {
        name: field.name,
        type: field.type === 'password' ? 'password' : 'text',
        required: field.required !== false,
        placeholder: field.placeholder || '',
        autocomplete: 'off',
      });
      extra.append(el('label', {}, field.label || field.name, input));
    }
  };
  form.onsubmit = async ev => {
    ev.preventDefault();
    const opt = options.find(x => x.value === select.value);
    if (!opt || opt.hidden || opt.value === item.current) return;
    const message = item.label + ' → ' + opt.label + (opt.confirm ? '\n' + opt.confirm : '');
    if (!(await ctx.confirm(message))) return;
    onBusyChange?.(true);
    const inputs = Object.fromEntries(Array.from(extra.querySelectorAll('input'), i => [i.name, i.value]));
    try {
      const result = await ctx.api(PAXX_SETTINGS_URL, {
        method: 'POST',
        body: {id: item.id, value: opt.value, inputs, confirm: true},
      });
      if (result.ok !== true || result.state !== 'applied' || result.current !== opt.value) {
        throw new Error(result.message || t('尚未确认设置已生效，请刷新核对', 'Could not confirm the setting was applied. Refresh to check.'));
      }
      ctx.notice(result.message || t('设备已确认设置', 'The printer confirmed the setting.'));
    } catch (e) {
      ctx.notice(e.status ? e.message : e.message + t('。请核对打印机的实际设置。', '. Check the actual setting on the printer.'));
    } finally {
      onBusyChange?.(false);
      if (!ctx.signal.aborted && onReload) await onReload();
    }
  };
  return el('div', {class: 'settings-row'},
    el('div', {}, el('h3', {}, item.label), el('p', {}, item.description || '')), form);
}

function metricTile(el, label, value) {
  return el('div', {class: 'u1-metric'}, el('small', {class: 'muted'}, label), el('strong', {}, value || '—'));
}

export function renderActionButtons(ctx, actions, {dangerOnly = false, onOutput} = {}) {
  const {el} = ctx;
  const list = (actions || []).filter(a => !a.hidden && Boolean(a.danger) === dangerOnly);
  if (!list.length) return null;
  const wrap = el('div', {class: 'u1-action-list'});
  const outBox = el('pre', {class: 'u1-log-out', hidden: true});
  const dlWrap = el('div', {class: 'row', hidden: true});
  let running = false;

  for (const act of list) {
    const btn = el('button', {
      type: 'button',
      class: dangerOnly ? 'danger' : '',
    }, act.label || act.id);
    btn.onclick = async () => {
      if (running) return;
      const msg1 = act.confirm || t(`确定要执行「${act.label || act.id}」吗？`, `Run ${act.label || act.id}?`);
      if (!(await ctx.confirm(msg1))) return;
      if (dangerOnly) {
        const msg2 = t(
          `再次确认危险操作：${act.label || act.id}\n${act.description || '此操作将修改系统状态或重启设备。'}`,
          `Confirm this advanced action again: ${act.label || act.id}\n${act.description || 'This action changes system state or restarts the printer.'}`,
        );
        if (!(await ctx.confirm(msg2))) return;
      }
      running = true;
      wrap.querySelectorAll('button').forEach(b => { b.disabled = true; });
      outBox.hidden = false;
      outBox.textContent = t('正在执行：', 'Running: ') + (act.label || act.id) + '…';
      dlWrap.hidden = true;
      dlWrap.replaceChildren();
      try {
        const res = await ctx.api(SYSTEM_ACTIONS_URL, {
          method: 'POST',
          body: {id: act.id, confirm: true},
        });
        ctx.notice(res.message || (t('已执行：', 'Completed: ') + (act.label || act.id)));
        outBox.textContent = (res.output || res.message || t('执行完成', 'Completed')).trim();
        if (res.download_file) {
          dlWrap.replaceChildren(el('a', {
            class: 'u1-pill-link',
            href: res.download_file,
            target: '_blank',
            rel: 'noopener',
            download: '',
          }, t('下载生成的诊断文件', 'Download the diagnostic file')));
          dlWrap.hidden = false;
        }
        onOutput?.(res);
      } catch (e) {
        outBox.textContent = t('执行失败：', 'Action failed: ') + e.message;
        ctx.notice(e.message);
      } finally {
        running = false;
        wrap.querySelectorAll('button').forEach(b => { b.disabled = false; });
      }
    };
    wrap.append(el('div', {class: 'u1-action-item'},
      el('div', {class: 'u1-action-text'},
        el('strong', {}, act.label || act.id),
        act.description ? el('p', {class: 'muted'}, act.description) : ''),
      btn));
  }
  return el('div', {class: 'stack'}, wrap, dlWrap, outBox);
}

export function renderSystemOverviewSection(ctx, state) {
  const {el} = ctx;
  const nodes = [];
  const ov = state.systemOverview;

  const summaryCard = el('article', {class: 'card stack'});
  summaryCard.append(el('div', {class: 'row u1-between'},
    el('h2', {}, t('系统概览', 'System overview')),
    ov?.current_version ? el('span', {class: 'u1-badge u1-badge-live'}, ov.current_version) : null));

  if (ov) {
    const metrics = el('div', {class: 'u1-stat-grid'},
      metricTile(el, t('当前固件版本', 'Current firmware version'), ov.current_version || 'unknown'),
      metricTile(el, t('A/B 活跃槽位', 'Active A/B boot slot'), ov.active_slot ? t(`槽位 ${ov.active_slot}`, `Slot ${ov.active_slot}`) : '—'),
      metricTile(el, t('运行时间', 'Uptime'), ov.uptime || '—'),
      metricTile(el, t('内核版本', 'Kernel version'), ov.kernel || '—'));
    if (ov.build_version) metrics.append(metricTile(el, t('构建版本', 'Build version'), ov.build_version));
    summaryCard.append(metrics);

    if (ov.error) {
      summaryCard.append(el('p', {class: 'muted u1-soft-note'}, t('PAXX 状态面板暂不可用：', 'PAXX status is currently unavailable: ') + ov.error));
    }
    const panels = Object.entries(ov.status || {}).filter(([, p]) => p && !p.hidden && Array.isArray(p.items) && p.items.length);
    if (panels.length) {
      const panelGrid = el('div', {class: 'u1-panel-grid'});
      for (const [, panel] of panels) {
        const list = el('dl', {class: 'u1-kv-list'});
        for (const item of panel.items) {
          list.append(el('div', {class: 'u1-kv-row'},
            el('dt', {}, item.label || item.source_label || ''),
            el('dd', {}, String(item.value ?? '—'))));
        }
        panelGrid.append(el('div', {class: 'u1-subpanel'}, el('h3', {}, panel.title || panel.source_title || ''), list));
      }
      summaryCard.append(panelGrid);
    }
  } else {
    summaryCard.append(el('p', {class: 'muted u1-soft-note'}, state.systemOverviewNote || t(
      '设备概览服务未连接，已展示可用本地模块。',
      'The device overview service is disconnected. Showing the available local modules.',
    )));
  }
  nodes.push(summaryCard);

  const actions = state.systemActions?.actions || [];
  const safeActions = renderActionButtons(ctx, actions, {dangerOnly: false});
  if (safeActions) {
    nodes.push(el('article', {class: 'card stack'},
      el('h2', {}, t('常用系统维护动作', 'System maintenance')),
      el('p', {class: 'muted'}, t(
        '重启 Klipper / Moonraker、采集诊断日志或检查 MCU / Tailscale 状态。',
        'Restart Klipper or Moonraker, collect diagnostic logs, or check MCU and Tailscale status.',
      )),
      safeActions));
  } else if (state.systemActionsNote) {
    nodes.push(el('article', {class: 'card stack'},
      el('h2', {}, t('常用系统维护动作', 'System maintenance')),
      el('p', {class: 'muted u1-soft-note'}, state.systemActionsNote)));
  }

  return nodes;
}

export function renderLocalUpgradeCard(ctx, state, helpers) {
  const {el} = ctx;
  const card = el('article', {class: 'card stack'});
  card.append(el('h2', {}, t('U1 本地固件升级（.bin）', 'Local U1 firmware update (.bin)')),
    el('p', {class: 'muted'}, t(
      '升级范围：U1 主机系统、主控 MCU 及四个工具头 MCU；不会刷写 ACE 料盒固件。',
      'Updates the U1 host, main controller MCU and four toolhead MCUs. ACE firmware has its own update process.',
    )));

  const fwFiles = state.firmwareFiles;
  const fwStatus = state.firmwareStatus;
  if (!fwFiles && !fwStatus) {
    card.append(el('p', {class: 'muted u1-soft-note'}, state.firmwareNote || t('本地固件升级服务未连接。', 'The local firmware update service is disconnected.')));
    return card;
  }

  const statusLine = el('div', {class: 'u1-subpanel stack'});
  const files = fwFiles?.files || [];
  const select = el('select', {'aria-label': t('选择本地 U1 固件文件', 'Choose a local U1 firmware file')});
  if (!files.length) {
    select.append(el('option', {value: '', selected: true}, t(
      '未在 U 盘或 /userdata/firmware 发现 .bin 文件',
      'No .bin files found on the USB drive or in /userdata/firmware',
    )));
  } else {
    select.append(el('option', {value: '', selected: true}, t('请选择本地 .bin 升级包…', 'Choose a local .bin update…')));
    for (const f of files) {
      select.append(el('option', {value: f.path}, `${f.name} (${formatBytes(f.size)})`));
    }
  }
  const prepareBtn = el('button', {type: 'button', disabled: !files.length}, t('校验并暂存', 'Verify and stage'));
  const startBtn = el('button', {type: 'button', class: 'primary', hidden: true}, t('开始升级 U1', 'Update U1'));
  const refreshBtn = el('button', {type: 'button'}, t('刷新文件列表', 'Refresh files'));
  const logNote = el('p', {class: 'muted u1-wrap'});
  let prepared = null;
  let busy = false;
  let pollTimer = null;

  function drawStatus(st) {
    if (!st) return;
    const pct = Number.isFinite(st.pct) ? ` · ${st.pct}%` : '';
    const err = st.error ? t(`\n错误：${st.error}`, `\nError: ${st.error}`) : '';
    statusLine.replaceChildren(
      el('div', {class: 'row u1-between'},
        el('strong', {}, t(`状态：${st.state || 'idle'}${pct}`, `Status: ${st.state || 'idle'}${pct}`)),
        el('small', {class: 'muted'}, t(`当前版本：${st.current_version || 'unknown'}`, `Current version: ${st.current_version || 'unknown'}`))),
      el('p', {class: 'muted u1-wrap'}, (st.msg || t('请选择本地固件', 'Choose local firmware')) + err));
    if (st.state === 'prepared' && prepared?.token) {
      startBtn.hidden = false;
      startBtn.disabled = busy;
    } else {
      startBtn.hidden = true;
    }
    if (['validating', 'flashing', 'reboot_pending'].includes(st.state) && !pollTimer) {
      pollTimer = setInterval(async () => {
        if (ctx.signal.aborted) { clearInterval(pollTimer); return; }
        try {
          const fresh = await ctx.api(FIRMWARE_STATUS_URL, {signal: ctx.signal});
          state.firmwareStatus = fresh;
          drawStatus(fresh);
          if (!['validating', 'flashing', 'reboot_pending'].includes(fresh.state)) {
            clearInterval(pollTimer);
            pollTimer = null;
          }
        } catch {}
      }, 1500);
      ctx.onCleanup(() => { if (pollTimer) clearInterval(pollTimer); });
    }
  }

  drawStatus(fwStatus || {state: 'idle', msg: t('请选择本地固件', 'Choose local firmware')});

  refreshBtn.onclick = async () => {
    if (busy) return;
    await helpers.reloadFirmwareFiles?.();
  };

  prepareBtn.onclick = async () => {
    if (busy || !select.value) {
      if (!select.value) ctx.notice(t('请先选择 .bin 固件文件', 'Choose a .bin firmware file first'));
      return;
    }
    busy = true;
    prepareBtn.disabled = true;
    logNote.textContent = t('正在复制并校验 SNMK 分区 MD5…', 'Copying firmware and verifying the SNMK partition MD5…');
    try {
      const res = await ctx.api(FIRMWARE_PREPARE_URL, {
        method: 'POST',
        body: {path: select.value, target: 'u1'},
      });
      prepared = res;
      logNote.textContent = t(
        `校验通过：${res.name || ''} · 版本 ${res.version || '未知'} · SHA-256 ${String(res.sha256 || '').slice(0, 16)}…`,
        `Verified: ${res.name || ''} · Version ${res.version || 'unknown'} · SHA-256 ${String(res.sha256 || '').slice(0, 16)}…`,
      );
      const st = await ctx.api(FIRMWARE_STATUS_URL, {signal: ctx.signal}).catch(() => null);
      if (st) { state.firmwareStatus = st; drawStatus(st); }
      startBtn.hidden = false;
      startBtn.disabled = false;
    } catch (e) {
      prepared = null;
      logNote.textContent = t('校验失败：', 'Verification failed: ') + e.message;
      ctx.notice(e.message);
    } finally {
      busy = false;
      prepareBtn.disabled = !files.length;
    }
  };

  startBtn.onclick = async () => {
    if (busy || !prepared?.token) return;
    const msg = t(
      `确认刷写 U1 本地固件？\n文件：${prepared.name}\n目标版本：${prepared.version || '未知'}\n升级过程中将暂停控制服务并自动重启，请勿断电！`,
      `Install the local U1 firmware?\nFile: ${prepared.name}\nTarget version: ${prepared.version || 'unknown'}\nControl services will pause and the printer will restart. Keep it powered on.`,
    );
    if (!(await ctx.confirm(msg))) return;
    busy = true;
    startBtn.disabled = true;
    try {
      await ctx.api(FIRMWARE_START_URL, {
        method: 'POST',
        body: {token: prepared.token},
      });
      ctx.notice(t('已启动 U1 固件升级，请保持供电', 'U1 firmware update started. Keep the printer powered on.'));
      const st = await ctx.api(FIRMWARE_STATUS_URL, {signal: ctx.signal}).catch(() => null);
      if (st) { state.firmwareStatus = st; drawStatus(st); }
    } catch (e) {
      ctx.notice(e.message);
    } finally {
      busy = false;
      startBtn.disabled = false;
    }
  };

  card.append(statusLine,
    el('div', {class: 'row'}, select, prepareBtn, refreshBtn, startBtn),
    logNote);
  return card;
}

export function renderDangerZoneCard(ctx, state) {
  const {el} = ctx;
  const actions = state.systemActions?.actions || [];
  const dangerNode = renderActionButtons(ctx, actions, {dangerOnly: true});
  if (!dangerNode) return null;
  return el('article', {class: 'card stack u1-danger-zone'},
    el('h2', {class: 'error'}, t('危险操作区', 'Advanced system actions')),
    el('p', {class: 'muted'}, t(
      '以下操作会重启系统、重置 PAXX 扩展设置或切换系统启动槽位，执行前需二次确认并保持打印机空闲。',
      'These actions restart the system, reset PAXX settings, or switch the boot slot. Keep the printer idle and confirm twice before continuing.',
    )),
    dangerNode);
}
