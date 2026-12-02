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
      el('h2', {}, 'ACE2K 固件版本、自构建下载与单台手动烧写'),
      el('p', {class: 'muted u1-soft-note'}, state.acefwNote || 'ACE 固件管理接口暂未连接。'))];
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
  unitCard.append(el('h2', {}, 'ACE2K 设备构建版本一览'),
    el('p', {class: 'muted'}, '实时查看已连接 ACE 的型号、协议、当前固件版本、空槽旋转支持与序列号 UID。'));

  if (!units.length) {
    unitCard.append(el('p', {class: 'muted'}, '暂未检测到 ACE 单元。'));
  } else {
    const tblWrap = el('div', {class: 'u1-table-wrap'});
    const table = el('table', {class: 'u1-table'},
      el('thead', {}, el('tr', {},
        el('th', {}, '料盒'), el('th', {}, '型号 / 协议'), el('th', {}, '当前固件'),
        el('th', {}, '空槽旋转'), el('th', {}, 'UID / 串口'))));
    const tbody = el('tbody');
    for (const u of units) {
      const rotBadge = u.dry_rotation_supported
        ? el('span', {class: 'u1-badge u1-badge-live'}, u.dry_rotation_enabled ? '已支持（已开）' : '已支持')
        : el('span', {class: 'u1-badge u1-badge-muted'}, '不支持');
      const fwBadge = el('span', {class: 'u1-badge ' + (u.firmware ? 'u1-badge-live' : 'u1-badge-muted')},
        u.firmware || (u.connected ? '未知' : '离线'));
      tbody.append(el('tr', {},
        el('td', {}, el('strong', {}, u.label || `ACE ${u.idx + 1}`),
          u.unit_name ? el('div', {class: 'muted'}, u.unit_name) : null,
          el('div', {class: 'muted'}, u.connected ? '在线' : '离线')),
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

  // 2. Custom -r2 / -jr2 comparison & download card
  const cmpCard = el('article', {class: 'card stack settings-card'});
  cmpCard.append(el('h2', {}, '自构建固件（-r2 / -jr2）下载与差异对比'),
    el('div', {class: 'u1-warn-box'},
      el('strong', {}, '硬件版本对应警告（请先核对上方“当前固件”再下载或暂存）'),
      el('p', {}, '• 原运行 0.17.0 的标准硬件盒体（如 J1 / J2 / J3）→ 请选用 0.17.0-r2'),
      el('p', {}, '• 原运行 0.17.0-j3e2 的 J3/E2 校准变体硬件（如 J4）→ 请选用 0.17.0-jr2'),
      el('p', {}, '• 注意：刷写固件后烘干学习计数会清零，首次完整加热周期会重新学习升温速率。')));

  if (comparisons.length) {
    const cWrap = el('div', {class: 'u1-table-wrap'});
    const cTable = el('table', {class: 'u1-table'},
      el('thead', {}, el('tr', {},
        el('th', {}, '版本'), el('th', {}, '来源'), el('th', {}, '适用硬件'),
        el('th', {}, '空槽旋转'), el('th', {}, 'J3/E2 校准'), el('th', {}, '说明'))));
    const cBody = el('tbody');
    for (const row of comparisons) {
      cBody.append(el('tr', {},
        el('td', {}, el('strong', {}, row.title || row.version)),
        el('td', {}, row.source || '—'),
        el('td', {}, row.hardware_target || '—'),
        el('td', {}, row.empty_dry_rotation
          ? el('span', {class: 'u1-badge u1-badge-live'}, '支持')
          : el('span', {class: 'u1-badge u1-badge-muted'}, '不支持')),
        el('td', {}, row.j3e2_calibration ? '包含' : '无'),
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
    }, `暂存 ${b.version} 用于单台烧写`);
    stageBtn.onclick = async () => {
      stageBtn.disabled = true;
      try {
        await ctx.api(ACEFW_STAGE_CUSTOM_URL, {method: 'POST', body: {version: b.version}});
        ctx.notice(`已暂存自构建固件 ${b.version}，请在下方选择单台 ACE 后烧写`);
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
      el('a', {class: 'u1-pill-link', href: dlUrl, download: b.filename}, `下载 ${b.filename}`),
      b.source_url ? el('a', {class: 'u1-pill-link', href: b.source_url, target: '_blank', rel: 'noopener'}, '源码与补丁说明 ↗') : null,
      stageBtn);

    buildsGrid.append(el('div', {class: 'u1-subpanel stack'},
      el('div', {class: 'row u1-between'},
        el('strong', {}, b.label || b.version),
        el('span', {class: 'u1-badge ' + (b.available_locally ? 'u1-badge-live' : 'u1-badge-restart')},
          b.available_locally ? `本地就绪 · ${formatBytes(b.size)}` : '本地镜像缺失')),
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
  flashCard.append(el('h2', {}, '单台手动烧写控制台（严禁批量自动刷写）'),
    el('p', {class: 'muted'}, '每次仅释放并烧写您明确选定的一台 ACE 串口，其余料盒保持正常连接。'));

  const stageRow = el('div', {class: 'row'});
  for (const up of upstreamBuilds) {
    const btn = el('button', {type: 'button'}, `拉取上游 ${up.version}`);
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await ctx.api(ACEFW_DOWNLOAD_URL, {method: 'POST', body: {version: up.version}});
        ctx.notice(`已下载并暂存上游 ${up.version}`);
        await helpers.reloadAceFw?.();
      } catch (e) { ctx.notice(e.message); }
      finally { btn.disabled = false; }
    };
    stageRow.append(btn);
  }

  const fileInput = el('input', {type: 'file', accept: '.bin,.swu', 'aria-label': '上传本地 ACE 固件 (.bin / .swu)'});
  const uploadBtn = el('button', {type: 'button'}, '上传本地固件 (.bin/.swu)');
  uploadBtn.onclick = async () => {
    const file = fileInput.files?.[0];
    if (!file) { ctx.notice('请先选择一个 .bin 或 .swu 固件文件'); return; }
    const fd = new FormData();
    fd.append('file', file);
    uploadBtn.disabled = true;
    try {
      await ctx.api(ACEFW_UPLOAD_URL, {method: 'POST', body: fd});
      ctx.notice('已上传并暂存：' + file.name);
      await helpers.reloadAceFw?.();
    } catch (e) { ctx.notice(e.message); }
    finally { uploadBtn.disabled = false; }
  };

  const stagedInfo = el('div', {class: 'u1-subpanel stack'});
  const img = staged.ace2k_image;
  if (staged.file) {
    const verLabel = img ? `ace2k ${img.version || '未知'}${img.known ? '（已校验白名单）' : '（未在白名单）'}` : '非 ace2k 镜像（如原厂 .bin / .swu）';
    stagedInfo.append(
      el('div', {class: 'row u1-between'},
        el('strong', {}, `当前暂存：${staged.file}`),
        el('span', {class: 'u1-badge u1-badge-live'}, formatBytes(staged.size))),
      el('p', {class: 'muted'}, verLabel + (img?.tested ? ` · ${img.tested}` : '') + (img?.error ? ` · 错误：${img.error}` : '')));
  } else {
    stagedInfo.append(el('p', {class: 'muted'}, '当前尚未暂存固件：请点击上方“暂存 -r2/-jr2”、拉取上游或上传本地文件。'));
  }

  const targetSelect = el('select', {'aria-label': '选择要烧写的单台 ACE'});
  targetSelect.append(el('option', {value: '', selected: true}, '请选择要烧写的单台 ACE'));
  for (const u of units) {
    targetSelect.append(el('option', {value: String(u.idx)},
      `${u.label || 'ACE ' + (u.idx + 1)} · 固件 ${u.firmware || '未知'} · ${u.unit_key || '无 UID'}`));
  }

  const factoryVerIn = el('input', {
    type: 'text',
    value: img ? '' : '1.1.31',
    placeholder: '若刷回原厂，填写目标版本号如 1.1.31',
    'aria-label': '目标固件版本号（刷回原厂时必填）',
  });
  const factoryRow = el('label', {class: 'u1-field', hidden: Boolean(!staged.file || img)},
    el('small', {class: 'muted'}, '非 ace2k 镜像目标版本（如刷回原厂填 1.1.31）'), factoryVerIn);

  const dryRunBtn = el('button', {type: 'button'}, '试运行检查 (Dry Run)');
  const flashBtn = el('button', {type: 'button', class: 'primary'}, '开始单台烧写');
  const statusBox = el('div', {class: 'u1-subpanel stack'});
  const logPre = el('pre', {class: 'u1-log-out', hidden: true});
  let pollTimer = null;

  function drawFlashStatus(st) {
    if (!st) return;
    const pct = Number.isFinite(st.pct) ? ` · ${st.pct}%` : '';
    const aceTxt = Number.isInteger(st.ace) ? `ACE ${st.ace + 1} · ` : '';
    statusBox.replaceChildren(
      el('div', {class: 'row u1-between'},
        el('strong', {}, `${aceTxt}烧写状态：${st.state || 'idle'}${pct}`),
        st.calibration ? el('small', {class: 'muted'}, `校准备份：${st.calibration}`) : null),
      el('p', {class: 'muted u1-wrap'}, (st.msg || '待命中') + (st.error ? `\n错误：${st.error}` : '')));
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
      ctx.notice('请先在下拉框中选择要烧写的单台 ACE');
      return;
    }
    const aceIdx = Number.parseInt(targetSelect.value, 10);
    const unit = units.find(u => u.idx === aceIdx);
    if (!unit) { ctx.notice('未找到所选 ACE'); return; }
    if (!dryRun && !staged.file) { ctx.notice('请先暂存或上传要烧写的固件文件'); return; }
    const targetVer = img ? (img.version || staged.file) : (factoryVerIn.value.trim() || staged.file || '未知');
    const title = dryRun ? '试运行检查 (Dry Run)' : '单台手动烧写';
    const confirmMsg = [
      `确认执行「${title}」？`,
      `目标设备：${unit.label || 'ACE ' + (aceIdx + 1)}`,
      `设备 UID：${unit.unit_key || '未知'}`,
      `当前固件：${unit.firmware || '未知'}`,
      `目标镜像：${staged.file || '未指定'} (${targetVer})`,
      dryRun ? '仅释放并查询单台串口，不写入闪存。' : '将只释放此单台 ACE 的串口并写入固件，写入期间切勿断电或拔出 USB。',
    ].join('\n');
    if (!(await ctx.confirm(confirmMsg))) return;
    flashBtn.disabled = true;
    dryRunBtn.disabled = true;
    try {
      const body = {ace: aceIdx, dry_run: dryRun};
      if (staged.upload_id) body.upload_id = staged.upload_id;
      if (!img && factoryVerIn.value.trim()) body.version = factoryVerIn.value.trim();
      await ctx.api(ACEFW_FLASH_URL, {method: 'POST', body});
      ctx.notice(`已启动 ACE ${aceIdx + 1} ${dryRun ? '试运行检查' : '单台烧写'}`);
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
      el('label', {class: 'u1-field'}, el('small', {class: 'muted'}, '目标单台 ACE（每次仅选一台）'), targetSelect),
      factoryRow),
    el('div', {class: 'row'}, flashBtn, dryRunBtn),
    statusBox,
    logPre);
  nodes.push(flashCard);

  // 4. Calibration backups
  const calCard = el('article', {class: 'card stack settings-card'});
  calCard.append(el('h2', {}, 'ACE 出厂校准备份'),
    el('p', {class: 'muted'}, '刷写 ace2k 前自动保存的出厂校准文件（每个 UID 保留最原始备份）。'));
  if (!calibrations.length) {
    calCard.append(el('p', {class: 'muted'}, '暂无出厂校准备份记录。'));
  } else {
    const calList = el('div', {class: 'stack'});
    for (const c of calibrations) {
      const name = typeof c === 'string' ? c : c.name;
      const meta = typeof c === 'string' ? '' : `${c.uid ? 'UID ' + c.uid + ' · ' : ''}${c.stamp || ''} · ${formatBytes(c.size)}`;
      calList.append(el('div', {class: 'u1-action-item'},
        el('div', {}, el('strong', {class: 'u1-mono'}, name), meta ? el('div', {class: 'muted'}, meta) : null),
        el('a', {class: 'u1-pill-link', href: `/multiace/api/acefw/calibration/${encodeURIComponent(name)}`, download: name}, '下载备份')));
    }
    calCard.append(calList);
  }
  nodes.push(calCard);

  return nodes;
}
