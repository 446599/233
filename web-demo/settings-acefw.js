import { t } from './i18n.js';

export const ACEFW_CATALOG_URL = '/multiace/api/acefw/catalog';
export const ACEFW_STATUS_URL = '/multiace/api/acefw/status';
export const ACEFW_FLASH_URL = '/multiace/api/acefw/flash';
export const ACEFW_STAGE_CUSTOM_URL = '/multiace/api/acefw/stage_custom';
export const ACEFW_DOWNLOAD_URL = '/multiace/api/acefw/download_ace2k';
export const ACEFW_UPLOAD_URL = '/multiace/api/acefw/upload';

function formatBytes(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n <= 0) return '—';
  if (n >= 1024 * 1024) return (n / (1024 * 1024)).toFixed(2) + ' MB';
  if (n >= 1024) return (n / 1024).toFixed(1) + ' KB';
  return n + ' B';
}

export function renderAceFwSection(ctx, state, helpers) {
  const {el} = ctx;
  const cat = state.acefwCatalog;
  if (!cat) {
    return [el('article', {class: 'card stack settings-card'},
      el('h2', {}, t('ACE2K 固件版本、自构建下载与单台手动烧写', 'ACE2K versions, custom builds and manual updates')),
      el('p', {class: 'muted u1-soft-note'}, state.acefwNote || t('ACE 固件管理接口暂未连接。', 'The ACE firmware service is disconnected.')))];
  }

  const units = cat.units || [];
  const customBuilds = cat.custom_builds || [];
  const comparisons = cat.version_comparison || [];
  const upstreamBuilds = (cat.upstream_builds || []).filter(b => b.download);
  const staged = cat.staged || {};
  const calibrations = cat.calibrations || [];
  const nodes = [];

  // 1. Live 4-unit version overview
  const unitCard = el('article', {class: 'card stack settings-card'});
  unitCard.append(el('h2', {}, t('ACE2K 设备构建版本一览', 'ACE2K firmware by device')),
    el('p', {class: 'muted'}, t(
      '实时查看已连接 ACE 的型号、协议、当前固件版本、空槽旋转支持与序列号 UID。',
      'See the model, protocol, firmware, empty-slot rotation support and UID for each connected ACE.',
    )));

  if (!units.length) {
    unitCard.append(el('p', {class: 'muted'}, t('暂未检测到 ACE 单元。', 'No ACE units detected.')));
  } else {
    const tblWrap = el('div', {class: 'u1-table-wrap'});
    const table = el('table', {class: 'u1-table'},
      el('thead', {}, el('tr', {},
        el('th', {}, t('料盒', 'ACE unit')), el('th', {}, t('型号 / 协议', 'Model / Protocol')), el('th', {}, t('当前固件', 'Current firmware')),
        el('th', {}, t('空槽旋转', 'Empty-slot rotation')), el('th', {}, t('UID / 串口', 'UID / Serial port')))));
    const tbody = el('tbody');
    for (const u of units) {
      const rotBadge = u.dry_rotation_supported
        ? el('span', {class: 'u1-badge u1-badge-live'}, u.dry_rotation_enabled ? t('已支持（已开）', 'Supported (enabled)') : t('已支持', 'Supported'))
        : el('span', {class: 'u1-badge u1-badge-muted'}, t('不支持', 'Unsupported'));
      const fwBadge = el('span', {class: 'u1-badge ' + (u.firmware ? 'u1-badge-live' : 'u1-badge-muted')},
        u.firmware || (u.connected ? t('未知', 'Unknown') : t('离线', 'Offline')));
      tbody.append(el('tr', {},
        el('td', {}, el('strong', {}, u.label || `ACE ${u.idx + 1}`),
          u.unit_name ? el('div', {class: 'muted'}, u.unit_name) : null,
          el('div', {class: 'muted'}, u.connected ? t('在线', 'Online') : t('离线', 'Offline'))),
        el('td', {}, `${u.model || '—'} / ${u.protocol || '—'}`),
        el('td', {}, fwBadge),
        el('td', {}, rotBadge),
        el('td', {class: 'u1-mono'},
          el('div', {}, u.unit_key || '—'),
          u.serial_path ? el('small', {class: 'muted'}, u.serial_path) : null)));
    }
    table.append(tbody);
    tblWrap.append(table);
    unitCard.append(tblWrap);
  }
  nodes.push(unitCard);

  // 2. Standard ACE2K comparison and download card
  const cmpCard = el('article', {class: 'card stack settings-card'});
  cmpCard.append(el('h2', {}, t('标准 ACE2K 固件下载与功能对比', 'Standard ACE2K downloads and feature comparison')),
    el('div', {class: 'u1-warn-box'},
      el('strong', {}, t('请先核对目标 ACE 和当前固件', 'Check the target ACE and its current firmware')),
      el('p', {}, t(
        '0.17.0-r2 适用于运行标准 ACE2K 固件的 ACE 2 Pro。使用专用固件的设备，请保留对应的固件。',
        '0.17.0-r2 is for ACE 2 Pro units running standard ACE2K firmware. Keep any device-specific firmware on its intended unit.',
      )),
      el('p', {}, t(
        '• 注意：刷写固件后烘干学习计数会清零，首次完整加热周期会重新学习升温速率。',
        '• Flashing clears the drying calibration counter. The first complete heating cycle learns the heating rate again.',
      ))));

  if (comparisons.length) {
    const cWrap = el('div', {class: 'u1-table-wrap'});
    const cTable = el('table', {class: 'u1-table'},
      el('thead', {}, el('tr', {},
        el('th', {}, t('版本', 'Version')), el('th', {}, t('来源', 'Source')), el('th', {}, t('适用硬件', 'Supported hardware')),
        el('th', {}, t('空槽旋转', 'Empty-slot rotation')), el('th', {}, t('说明', 'Notes')))));
    const cBody = el('tbody');
    for (const row of comparisons) {
      cBody.append(el('tr', {},
        el('td', {}, el('strong', {}, row.title || row.version)),
        el('td', {}, row.source || '—'),
        el('td', {}, row.hardware_target || '—'),
        el('td', {}, row.empty_dry_rotation
          ? el('span', {class: 'u1-badge u1-badge-live'}, t('支持', 'Supported'))
          : el('span', {class: 'u1-badge u1-badge-muted'}, t('不支持', 'Unsupported'))),
        el('td', {}, row.notes || '')));
    }
    cTable.append(cBody);
    cWrap.append(cTable);
    cmpCard.append(cWrap);
  }

  const buildsGrid = el('div', {class: 'u1-builds-grid'});
  for (const b of customBuilds) {
    const dlUrl = b.download_url || `/multiace/api/acefw/custom/${encodeURIComponent(b.filename)}`;
    const stageBtn = el('button', {
      type: 'button',
      class: 'primary',
      disabled: b.available_locally === false,
    }, t(`暂存 ${b.version} 用于单台烧写`, `Stage ${b.version} for one ACE`));
    stageBtn.onclick = async () => {
      stageBtn.disabled = true;
      try {
        await ctx.api(ACEFW_STAGE_CUSTOM_URL, {method: 'POST', body: {version: b.version}});
        ctx.notice(t(`已暂存自构建固件 ${b.version}，请在下方选择单台 ACE 后烧写`, `Staged custom firmware ${b.version}. Select one ACE below to install it.`));
        await helpers.reloadAceFw?.();
      } catch (e) {
        ctx.notice(e.message);
      } finally {
        stageBtn.disabled = b.available_locally === false;
      }
    };

    const diffs = el('ul', {class: 'u1-diff-list'});
    for (const d of b.differences || []) diffs.append(el('li', {}, d));

    const links = el('div', {class: 'row'},
      el('a', {class: 'u1-pill-link', href: dlUrl, download: b.filename}, t(`下载 ${b.filename}`, `Download ${b.filename}`)),
      b.source_url ? el('a', {class: 'u1-pill-link', href: b.source_url, target: '_blank', rel: 'noopener'}, t('源码与补丁说明 ↗', 'Source and patch notes ↗')) : null,
      stageBtn);

    buildsGrid.append(el('div', {class: 'u1-subpanel stack'},
      el('div', {class: 'row u1-between'},
        el('strong', {}, b.label || b.version),
        el('span', {class: 'u1-badge ' + (b.available_locally ? 'u1-badge-live' : 'u1-badge-restart')},
          b.available_locally ? t(`本地就绪 · ${formatBytes(b.size)}`, `Local file ready · ${formatBytes(b.size)}`) : t('本地镜像缺失', 'Local image unavailable'))),
      el('p', {class: 'muted'}, b.hardware_target || ''),
      el('p', {}, b.summary || ''),
      diffs,
      b.sha256 ? el('small', {class: 'muted u1-mono u1-wrap'}, `SHA-256: ${b.sha256}`) : null,
      links));
  }
  cmpCard.append(buildsGrid);
  nodes.push(cmpCard);

  // 3. Single-unit manual flash console
  const flashCard = el('article', {class: 'card stack settings-card'});
  flashCard.append(el('h2', {}, t('单台手动烧写控制台（严禁批量自动刷写）', 'Manual update for one ACE')),
    el('p', {class: 'muted'}, t(
      '每次仅释放并烧写您明确选定的一台 ACE 串口，其余料盒保持正常连接。',
      'Only the selected ACE serial port is released for the update. Other units stay connected.',
    )));

  const stageRow = el('div', {class: 'row'});
  for (const up of upstreamBuilds) {
    const btn = el('button', {type: 'button'}, t(`拉取上游 ${up.version}`, `Download upstream ${up.version}`));
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await ctx.api(ACEFW_DOWNLOAD_URL, {method: 'POST', body: {version: up.version}});
        ctx.notice(t(`已下载并暂存上游 ${up.version}`, `Downloaded and staged upstream ${up.version}`));
        await helpers.reloadAceFw?.();
      } catch (e) { ctx.notice(e.message); }
      finally { btn.disabled = false; }
    };
    stageRow.append(btn);
  }

  const fileInput = el('input', {type: 'file', accept: '.bin,.swu', 'aria-label': t('上传本地 ACE 固件 (.bin / .swu)', 'Upload local ACE firmware (.bin / .swu)')});
  const uploadBtn = el('button', {type: 'button'}, t('上传本地固件 (.bin/.swu)', 'Upload local firmware (.bin/.swu)'));
  uploadBtn.onclick = async () => {
    const file = fileInput.files?.[0];
    if (!file) { ctx.notice(t('请先选择一个 .bin 或 .swu 固件文件', 'Choose a .bin or .swu firmware file first')); return; }
    const fd = new FormData();
    fd.append('file', file);
    uploadBtn.disabled = true;
    try {
      await ctx.api(ACEFW_UPLOAD_URL, {method: 'POST', body: fd});
      ctx.notice(t('已上传并暂存：', 'Uploaded and staged: ') + file.name);
      await helpers.reloadAceFw?.();
    } catch (e) { ctx.notice(e.message); }
    finally { uploadBtn.disabled = false; }
  };

  const stagedInfo = el('div', {class: 'u1-subpanel stack'});
  const img = staged.ace2k_image;
  if (staged.file) {
    const verLabel = img ? `ace2k ${img.version || t('未知', 'Unknown')}${img.known ? t('（已校验白名单）', ' (allowlist verified)') : t('（未在白名单）', ' (outside the allowlist)')}` : t('非 ace2k 镜像（如原厂 .bin / .swu）', 'Non-ACE2K image (for example, a stock .bin or .swu)');
    stagedInfo.append(
      el('div', {class: 'row u1-between'},
        el('strong', {}, t(`当前暂存：${staged.file}`, `Staged: ${staged.file}`)),
        el('span', {class: 'u1-badge u1-badge-live'}, formatBytes(staged.size))),
      el('p', {class: 'muted'}, verLabel + (img?.tested ? ` · ${img.tested}` : '') + (img?.error ? t(` · 错误：${img.error}`, ` · Error: ${img.error}`) : '')));
  } else {
    stagedInfo.append(el('p', {class: 'muted'}, t(
      '还没有暂存固件。可暂存标准 -r2、下载上游固件，或上传适用的本地文件。',
      'No staged firmware. Stage standard -r2, download upstream firmware, or upload a suitable local file.',
    )));
  }

  const targetSelect = el('select', {'aria-label': t('选择要烧写的单台 ACE', 'Select one ACE to update')});
  targetSelect.append(el('option', {value: '', selected: true}, t('请选择要烧写的单台 ACE', 'Choose one ACE to update')));
  for (const u of units) {
    targetSelect.append(el('option', {value: String(u.idx)},
      t(
        `${u.label || 'ACE ' + (u.idx + 1)} · 固件 ${u.firmware || '未知'} · ${u.unit_key || '无 UID'}`,
        `${u.label || 'ACE ' + (u.idx + 1)} · Firmware ${u.firmware || 'unknown'} · ${u.unit_key || 'No UID'}`,
      )));
  }

  const factoryVerIn = el('input', {
    type: 'text',
    value: img ? '' : '1.1.31',
    placeholder: t('若刷回原厂，填写目标版本号如 1.1.31', 'Enter the stock firmware version, such as 1.1.31'),
    'aria-label': t('目标固件版本号（刷回原厂时必填）', 'Target firmware version (required for stock firmware)'),
  });
  const factoryRow = el('label', {class: 'u1-field', hidden: Boolean(!staged.file || img)},
    el('small', {class: 'muted'}, t(
      '非 ace2k 镜像目标版本（如刷回原厂填 1.1.31）',
      'Target version for a non-ACE2K image (e.g. 1.1.31 for stock firmware)',
    )), factoryVerIn);

  const dryRunBtn = el('button', {type: 'button'}, t('试运行检查 (Dry Run)', 'Dry run'));
  const flashBtn = el('button', {type: 'button', class: 'primary'}, t('开始单台烧写', 'Start ACE update'));
  const statusBox = el('div', {class: 'u1-subpanel stack'});
  const logPre = el('pre', {class: 'u1-log-out', hidden: true});
  let pollTimer = null;

  function drawFlashStatus(st) {
    if (!st) return;
    const pct = Number.isFinite(st.pct) ? ` · ${st.pct}%` : '';
    const aceTxt = Number.isInteger(st.ace) ? `ACE ${st.ace + 1} · ` : '';
    statusBox.replaceChildren(
      el('div', {class: 'row u1-between'},
        el('strong', {}, t(`${aceTxt}烧写状态：${st.state || 'idle'}${pct}`, `${aceTxt}Update status: ${st.state || 'idle'}${pct}`)),
        st.calibration ? el('small', {class: 'muted'}, t(`校准备份：${st.calibration}`, `Calibration backup: ${st.calibration}`)) : null),
      el('p', {class: 'muted u1-wrap'}, (st.msg || t('待命中', 'Standby')) + (st.error ? t(`\n错误：${st.error}`, `\nError: ${st.error}`) : '')));
    const lines = Array.isArray(st.log) ? st.log : [];
    if (lines.length) {
      logPre.hidden = false;
      logPre.textContent = lines.slice(-24).join('\n');
    } else {
      logPre.hidden = true;
    }
    const active = ['releasing', 'flashing', 'resuming'].includes(st.state);
    flashBtn.disabled = active;
    dryRunBtn.disabled = active;
    if (active && !pollTimer) {
      pollTimer = setInterval(async () => {
        if (ctx.signal.aborted) { clearInterval(pollTimer); return; }
        try {
          const fresh = await ctx.api(ACEFW_STATUS_URL, {signal: ctx.signal});
          state.acefwCatalog.flash_status = fresh;
          drawFlashStatus(fresh);
          if (!['releasing', 'flashing', 'resuming'].includes(fresh.state)) {
            clearInterval(pollTimer);
            pollTimer = null;
            await helpers.reloadAceFw?.();
          }
        } catch {}
      }, 1000);
      ctx.onCleanup(() => { if (pollTimer) clearInterval(pollTimer); });
    }
  }
  drawFlashStatus(cat.flash_status);

  async function triggerFlash(dryRun) {
    if (targetSelect.value === '') {
      ctx.notice(t('请先在下拉框中选择要烧写的单台 ACE', 'Choose one ACE from the list first'));
      return;
    }
    const aceIdx = Number.parseInt(targetSelect.value, 10);
    const unit = units.find(u => u.idx === aceIdx);
    if (!unit) { ctx.notice(t('未找到所选 ACE', 'The selected ACE could not be found')); return; }
    if (!dryRun && !staged.file) { ctx.notice(t('请先暂存或上传要烧写的固件文件', 'Stage or upload a firmware file first')); return; }
    const targetVer = img ? (img.version || staged.file) : (factoryVerIn.value.trim() || staged.file || t('未知', 'Unknown'));
    const title = dryRun ? t('试运行检查 (Dry Run)', 'Dry run') : t('单台手动烧写', 'Manual ACE update');
    const confirmMsg = [
      t(`确认执行「${title}」？`, `Run ${title}?`),
      t(`目标设备：${unit.label || 'ACE ' + (aceIdx + 1)}`, `Target device: ${unit.label || 'ACE ' + (aceIdx + 1)}`),
      t(`设备 UID：${unit.unit_key || '未知'}`, `Device UID: ${unit.unit_key || 'unknown'}`),
      t(`当前固件：${unit.firmware || '未知'}`, `Current firmware: ${unit.firmware || 'unknown'}`),
      t(`目标镜像：${staged.file || '未指定'} (${targetVer})`, `Target image: ${staged.file || 'unspecified'} (${targetVer})`),
      dryRun ? t('仅释放并查询单台串口，不写入闪存。', 'The dry run opens and queries one serial port without writing to flash.') : t(
        '将只释放此单台 ACE 的串口并写入固件，写入期间切勿断电或拔出 USB。',
        'Only the selected ACE serial port will be released and written. Keep it powered on and the USB cable connected.',
      ),
    ].join('\n');
    if (!(await ctx.confirm(confirmMsg))) return;
    flashBtn.disabled = true;
    dryRunBtn.disabled = true;
    try {
      const body = {ace: aceIdx, dry_run: dryRun};
      if (staged.upload_id) body.upload_id = staged.upload_id;
      if (!img && factoryVerIn.value.trim()) body.version = factoryVerIn.value.trim();
      await ctx.api(ACEFW_FLASH_URL, {method: 'POST', body});
      ctx.notice(t(`已启动 ACE ${aceIdx + 1} ${dryRun ? '试运行检查' : '单台烧写'}`, `ACE ${aceIdx + 1} ${dryRun ? 'dry run' : 'firmware update'} started`));
      const st = await ctx.api(ACEFW_STATUS_URL, {signal: ctx.signal}).catch(() => null);
      if (st) drawFlashStatus(st);
    } catch (e) {
      ctx.notice(e.message);
      flashBtn.disabled = false;
      dryRunBtn.disabled = false;
    }
  }

  dryRunBtn.onclick = () => triggerFlash(true);
  flashBtn.onclick = () => triggerFlash(false);

  flashCard.append(
    el('div', {class: 'row'}, stageRow, fileInput, uploadBtn),
    stagedInfo,
    el('div', {class: 'u1-inline-grid'},
      el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, t('目标单台 ACE（每次仅选一台）', 'Target ACE (one unit at a time)')), targetSelect),
      factoryRow),
    el('div', {class: 'row'}, flashBtn, dryRunBtn),
    statusBox,
    logPre);
  nodes.push(flashCard);

  // 4. Calibration backups
  const calCard = el('article', {class: 'card stack settings-card'});
  calCard.append(el('h2', {}, t('ACE 出厂校准备份', 'ACE factory calibration backups')),
    el('p', {class: 'muted'}, t(
      '刷写 ace2k 前自动保存的出厂校准文件（每个 UID 保留最原始备份）。',
      'The original factory calibration is saved for each UID before installing ACE2K.',
    )));
  if (!calibrations.length) {
    calCard.append(el('p', {class: 'muted'}, t('暂无出厂校准备份记录。', 'No factory calibration backups yet.')));
  } else {
    const calList = el('div', {class: 'stack'});
    for (const c of calibrations) {
      const name = typeof c === 'string' ? c : c.name;
      const meta = typeof c === 'string' ? '' : `${c.uid ? 'UID ' + c.uid + ' · ' : ''}${c.stamp || ''} · ${formatBytes(c.size)}`;
      calList.append(el('div', {class: 'u1-action-item'},
        el('div', {}, el('strong', {class: 'u1-mono'}, name), meta ? el('div', {class: 'muted'}, meta) : null),
        el('a', {class: 'u1-pill-link', href: `/multiace/api/acefw/calibration/${encodeURIComponent(name)}`, download: name}, t('下载备份', 'Download backup'))));
    }
    calCard.append(calList);
  }
  nodes.push(calCard);

  return nodes;
}
