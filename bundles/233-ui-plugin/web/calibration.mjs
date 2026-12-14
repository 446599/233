const text = {
  zh: {
    title:'料路长度校准', description:'使用 MultiACE 官方校准流程。会实际驱动所选 ACE 槽和喷头之间的耗材；先确认机器空闲、料路通畅，校准期间不要操作同一条料路。',
    state:'校准状态', noHub:'没有在线 ACE', route:'选择要测量的料路。保存范围可选整台 ACE 或单槽。',
    jack:'Hub 插口', slot:'ACE 槽位', head:'目标喷头', scope:'保存范围', aceScope:'整台 ACE', slotScope:'单槽',
    ready:'可开始。喷头传感器须确认无料，选中槽入口须有料；MultiACE 会继续检查工作模式和运动状态。',
    multiHint:'当前为 multi 模式，ACE 槽号必须与喷头号相同。',
    start:'开始测量并进料到喷头', feed:'继续进料', stop:'停止当前动作', cancel:'取消校准', resume:'继续校准', home:'退回 ACE 停放点',
    retract10:'向 ACE 回撤 10 mm', retract50:'向 ACE 回撤 50 mm', retract100:'向 ACE 回撤 100 mm',
    mark:'标记 Y 分料器位置', returnPark:'继续退回 ACE 停放点', verify:'按测量值验证完整往返', verifySaved:'验证已保存的长度',
    verifyContinue:'继续验证', verifyPause:'暂停验证', verifyResume:'继续验证',
    jogMinus:'向 ACE 微调 2 mm', jogPlus:'向喷头微调 2 mm',
    apply:'保存校准长度', reset:'结束并清除校准状态',
    busy:'正在执行校准动作…', progress:'料尖位置', source:'测量依据',
    load:'进料长度', swap:'越过 Y 的换料回撤', retract:'完整退回 ACE 长度',
    tip:'请观察料尖位置；在料尖刚退过 Y 分料器时点击“标记 Y”，再继续退回 ACE。',
    stateNames:{idle:'待机',prepared:'已准备',feeding:'进料至喷头',at_sensor:'已到喷头传感器',retract_ready:'等待标记 Y 位置',retracting:'回撤中',swap_marked:'Y 位置已标记',returning:'返回 ACE 停放点',complete:'测量完成，建议验证',verified:'往返验证通过',
      feed_paused:'进料已暂停',return_paused:'回盒已暂停',verify_paused:'验证已暂停',verifying_feed:'验证：进料中',verify_toolhead:'验证：喷头位置',verify_toolhead_adjust:'验证：微调喷头位置',verify_toolhead_adjusting:'验证：微调中',verifying_splitter:'验证：通过 Y 分料器',verify_splitter:'验证：检查 Y 分料器位置',verify_splitter_adjusting:'验证：调整 Y 位置',verifying_return:'验证：回盒中',homing:'正在退回 ACE',cancelled:'已取消',failed:'校准失败'},
    confirmStart:'将按 MultiACE 官方校准流程驱动所选料路，从 ACE 送至目标喷头。请确认打印机空闲、料尖位于 ACE 内且目标喷头无料。继续？',
    confirmVerify:'将按测量得到的长度执行一次进料、Y 位置检查和回盒验证。继续？',
    confirmApply:'只保存所选 ACE / 槽位的进料、换料回撤和完整退回长度到 MultiACE 配置；不会自动重启，设置将在 Klipper 重启后生效。继续？',
    saved:'已写入 MultiACE 配置。新长度将在 Klipper 重启后生效。', resetConfirm:'清除校准会话状态？仅在料尖已停放在 ACE 内时确认。',
    unavailable:'校准状态暂不可用', accepted:'操作已提交', failed:'操作失败',
  },
  en: {
    title:'Filament path calibration', description:'Uses the official MultiACE calibration flow. It drives filament between the selected ACE lane and toolhead. Keep the printer idle and do not operate this route during calibration.',
    state:'Calibration state', noHub:'No ACE is online', route:'Choose a route. Save values for the whole ACE or only the selected slot.',
    jack:'Hub port', slot:'ACE slot', head:'Toolhead', scope:'Save scope', aceScope:'ACE', slotScope:'Slot',
    ready:'Ready to start. The toolhead sensor must be empty and the selected ACE inlet occupied. MultiACE checks mode and motion state.',
    multiHint:'In multi mode, slot and toolhead numbers must match.',
    start:'Start and feed to toolhead', feed:'Continue feeding', stop:'Stop current move', cancel:'Cancel calibration', resume:'Resume calibration', home:'Return filament to ACE park',
    retract10:'Retract 10 mm toward ACE', retract50:'Retract 50 mm toward ACE', retract100:'Retract 100 mm toward ACE',
    mark:'Mark Y splitter position', returnPark:'Continue to ACE park', verify:'Verify measured round trip', verifySaved:'Verify saved lengths',
    verifyContinue:'Continue verification', verifyPause:'Pause verification', verifyResume:'Resume verification',
    jogMinus:'Jog 2 mm toward ACE', jogPlus:'Jog 2 mm toward head',
    apply:'Save calibration lengths', reset:'Finish and clear calibration state',
    busy:'Calibration action running…', progress:'Tip position', source:'Measurement source',
    load:'Load length', swap:'Swap retract past Y', retract:'Full return to ACE',
    tip:'Watch the tip. When it has just cleared the Y splitter, select “Mark Y”, then continue to the ACE park point.',
    stateNames:{idle:'Idle',prepared:'Prepared',feeding:'Feeding to toolhead',at_sensor:'Toolhead sensor reached',retract_ready:'Ready to mark Y',retracting:'Retracting',swap_marked:'Y position marked',returning:'Returning to ACE park',complete:'Measurement complete; verify recommended',verified:'Round-trip verified',feed_paused:'Feed paused',return_paused:'Return paused',verify_paused:'Verification paused',verifying_feed:'Verifying: feeding',verify_toolhead:'Verifying: toolhead position',verify_toolhead_adjust:'Verifying: adjust toolhead position',verify_toolhead_adjusting:'Verifying: adjusting toolhead',verifying_splitter:'Verifying: crossing Y splitter',verify_splitter:'Verifying: check Y position',verify_splitter_adjusting:'Verifying: adjusting Y position',verifying_return:'Verifying: returning to ACE',homing:'Returning to ACE',cancelled:'Cancelled',failed:'Calibration failed'},
    confirmStart:'This starts the official MultiACE calibration and feeds the selected lane to the toolhead. Confirm the printer is idle, filament is parked in the ACE, and the toolhead is empty. Continue?',
    confirmVerify:'The printer will run a measured feed, Y-splitter check and return to ACE. Continue?',
    confirmApply:'Save only the selected ACE / slot load, swap-retract and full-return lengths to MultiACE config? Klipper will not restart; the values take effect after a Klipper restart.',
    saved:'Saved to MultiACE config. The new lengths take effect after a Klipper restart.', resetConfirm:'Clear the calibration session? Confirm only when the tip is parked inside the ACE.',
    unavailable:'Calibration status unavailable', accepted:'Action submitted', failed:'Action failed',
  },
};

const make = (tag, value, cls) => {
  const el = document.createElement(tag);
  if (value != null) el.textContent = value;
  if (cls) el.className = cls;
  return el;
};

const moving = new Set(['feeding','retracting','returning','feed_jogging','homing',
  'verifying_feed','verifying_splitter','verifying_return',
  'verify_toolhead_adjusting','verify_splitter_adjusting']);
const paused = new Set(['feed_paused','return_paused','verify_paused']);

function ensureOptions(select, values, preferred) {
  const next = values.map(row => `${row.value}:${row.label}`).join('|');
  if (select.dataset.options === next) return;
  const old = select.value;
  select.replaceChildren(...values.map(row => {
    const option = document.createElement('option');
    option.value = row.value;
    option.textContent = row.label;
    return option;
  }));
  select.dataset.options = next;
  const use = values.some(row => String(row.value) === String(old)) ? old : preferred;
  if (use != null && values.some(row => String(row.value) === String(use))) select.value = String(use);
}

export function mountCalibration(roots, {requestHeaders, calibrationApi, calibrationActionApi}) {
  let state = null;
  let timer = null;
  let stopped = false;
  let refreshInFlight = false;
  let busy = false;
  let error = '';
  let message = '';
  let tab = 'material';
  const lang = () => roots.language.value === 'en' ? 'en' : 'zh';
  const word = key => text[lang()][key];
  const setTab = next => {
    tab = next;
    roots.materialView.hidden = next !== 'material';
    roots.calibrationView.hidden = next !== 'calibration';
    roots.tabMaterial.setAttribute('aria-pressed', String(next === 'material'));
    roots.tabCalibration.setAttribute('aria-pressed', String(next === 'calibration'));
    clearTimeout(timer);
    if (next === 'calibration') refresh();
  };
  roots.tabMaterial.addEventListener('click', () => setTab('material'));
  roots.tabCalibration.addEventListener('click', () => setTab('calibration'));
  const routeControls = [roots.calJack, roots.calSlot, roots.calHead, roots.calScope];
  const routeValue = () => ({jack:roots.calJack.value, slot:Number(roots.calSlot.value),
    head:Number(roots.calHead.value), scope:roots.calScope.value});

  function routeBinding() {
    const route = routeValue();
    const hub = (state?.hubs || []).find(row => row.jack === route.jack);
    return hub?.unit ? {...route, unit_key:hub.unit.key} : route;
  }
  const post = async body => {
    if (busy) return;
    busy = true;
    error = '';
    message = '';
    render();
    try {
      const response = await fetch(calibrationActionApi, {method:'POST',
        headers:{...requestHeaders(), 'Content-Type':'application/json'},
        body:JSON.stringify(body), cache:'no-store', signal:AbortSignal.timeout(10000)});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || ('HTTP ' + response.status));
      message = word('accepted');
      await refresh();
    } catch (e) {
      error = e?.message || word('failed');
    } finally {
      busy = false;
      render();
    }
  };

  function action(label, name, more = {}, confirmText = '') {
    const button = make('button', label);
    button.type = 'button';
    button.disabled = busy || !!state?.operation?.active;
    button.addEventListener('click', () => {
      if (confirmText && !window.confirm(confirmText)) return;
      post({action:name, ...routeBinding(), session_id:state?.calibration?.session_id, ...more});
    });
    roots.calibrationControls.append(button);
  }

  function renderRoute() {
    const hubs = (state?.hubs || []).filter(row => row.state === 'online' && row.unit);
    const jackValues = hubs.map(row => ({value:row.jack, label:`${row.jack} · ACE ${row.jack.slice(1)}`}));
    const calibration = state?.calibration || {};
    const boundHub = hubs.find(row => row.unit.upstream_index === calibration.ace);
    const routeLocked = calibration.state && calibration.state !== 'idle';
    const preferredJack = boundHub?.jack || roots.calJack.value || jackValues[0]?.value;
    ensureOptions(roots.calJack, jackValues, preferredJack);
    if (routeLocked && boundHub) roots.calJack.value = boundHub.jack;
    if (routeLocked && calibration.slot != null) roots.calSlot.value = String(calibration.slot);
    if (routeLocked && calibration.head != null) roots.calHead.value = String(calibration.head);
    const slots = Array.from({length:4}, (_,i) => ({value:i, label:`${word('slot')} ${i+1}`}));
    const heads = (state?.heads || []).filter(row => row.ace_driven === true)
      .map(row => ({value:row.head, label:`${word('head')} ${row.head+1}`}));
    ensureOptions(roots.calSlot, slots, calibration.slot ?? 0);
    ensureOptions(roots.calHead, heads.length ? heads : [{value:0,label:`${word('head')} 1`}], calibration.head ?? 0);
    roots.calScope.options[0].textContent = word('aceScope');
    roots.calScope.options[1].textContent = word('slotScope');
    if (calibration.scope && routeLocked && !['complete','verified'].includes(calibration.state))
      roots.calScope.value = calibration.scope;
    routeControls.forEach(control => { control.disabled = busy || !!state?.operation?.active || !!routeLocked; });
    roots.calScope.disabled = busy || !!state?.operation?.active
      || (!!routeLocked && !['complete','verified'].includes(calibration.state));
    roots.routeHint.textContent = state?.mode === 'multi' ? word('multiHint') : word('ready');
    if (!jackValues.length) roots.calibrationState.textContent = word('noHub');
  }

  function render() {
    const w = text[lang()];
    document.getElementById('label-jack').textContent = w.jack;
    document.getElementById('label-slot').textContent = w.slot;
    document.getElementById('label-head').textContent = w.head;
    document.getElementById('label-scope').textContent = w.scope;
    roots.tabMaterial.textContent = lang() === 'en' ? 'Filament' : '耗材状态';
    roots.tabCalibration.textContent = lang() === 'en' ? 'Path calibration' : '料路测量';
    roots.calibrationDescription.textContent = w.description;
    renderRoute();
    const c = state?.calibration || {};
    const stateName = w.stateNames[c.state] || c.state || w.unavailable;
    const operation = state?.operation?.active;
    const lastOperation = state?.operation?.last;
    roots.calibrationState.textContent = state?.health === 'live'
      ? `${w.state}: ${operation ? w.busy : stateName}`
      : (state?.error || w.unavailable);
    const source = lang() === 'en'
      ? (c.load_source === 'encoder' ? 'Encoder' : c.load_source === 'wheel' ? 'Measuring wheel' : 'Time estimate')
      : (c.load_source === 'encoder' ? '编码器' : c.load_source === 'wheel' ? '送料轮' : '时间估算');
    const values = [
      `${w.progress}: ${c.tip_position_mm == null ? '—' : Math.round(c.tip_position_mm) + ' mm'}`,
      `${w.source}: ${c.load_length_mm == null ? '—' : source}`,
      `${w.load}: ${c.load_length_mm == null ? '—' : c.load_length_mm + ' mm'}`,
      `${w.swap}: ${c.swap_retract_length_mm == null ? '—' : c.swap_retract_length_mm + ' mm'}`,
      `${w.retract}: ${c.retract_length_mm == null ? '—' : c.retract_length_mm + ' mm'}`,
    ];
    const guard = state?.guard;
    if (c.max_feed_mm > 0)
      values.unshift((lang() === 'en' ? 'Commanded ' : '进料指令 ') +
        c.commanded_feed_mm + ' / ' + c.max_feed_mm + ' mm');
    if (guard?.reported_mm != null)
      values.unshift((lang() === 'en' ? 'ACE reported ' : 'ACE 报告 ') + guard.reported_mm + ' mm');
    roots.calibrationMeasurements.textContent = values.join(' · ');
    roots.routeHint.textContent = state?.mode === 'multi' ? w.multiHint : w.ready;
    const operationError = lastOperation?.target?.action?.startsWith('calibration_')
      && lastOperation.state === 'failed' ? lastOperation.error : '';
    const savedMessage = lastOperation?.target?.action === 'calibration_apply'
      && lastOperation.state === 'submitted' ? w.saved : '';
    roots.calibrationMessage.textContent = error || operationError || c.error || savedMessage || message || w.tip;
    roots.calibrationMessage.hidden = !error && !operationError && !c.error && !savedMessage && !message
      && c.state !== 'at_sensor' && c.state !== 'retract_ready';
    roots.calibrationMessage.classList.toggle('message-error', !!error || !!operationError || !!c.error);
    if (guard?.halted) {
      roots.calibrationMessage.textContent = lang() === 'en'
        ? 'Motion interrupted. Check filament position before recovery.'
        : '进退料异常。请核对实际线头位置，当前测量不可保存。';
      roots.calibrationMessage.hidden = false;
      roots.calibrationMessage.classList.add('message-error');
    }
    roots.calibrationControls.replaceChildren();
    const requestBusy = busy || !!operation;
    if (!state || state.health !== 'live') return;
    if (moving.has(c.state)) {
      if (['verify_toolhead_adjusting','verify_splitter_adjusting'].includes(c.state))
        action(w.stop, 'cancel');
      else action(w.stop, c.state.startsWith('verify_') || c.state.startsWith('verifying_')
        ? 'verify_pause' : 'stop');
      action(w.cancel, 'cancel', {}, w.resetConfirm);
      return;
    }
    if (guard?.halted) {
      if (!['failed', 'cancelled'].includes(c.state)) action(w.cancel, 'cancel', {}, w.resetConfirm);
      return;
    }
    if (paused.has(c.state)) {
      action(w.resume, c.state === 'verify_paused' ? 'verify_resume' : 'resume');
      action(w.cancel, 'cancel', {}, w.resetConfirm);
      return;
    }
    if (['idle','cancelled','failed'].includes(c.state)) {
      if (c.state === 'idle') {
        const route = routeBinding();
        const hub = (state.hubs || []).find(row => row.jack === route.jack);
        const slot = hub?.slots?.find(row => row.slot === route.slot);
        const head = (state.heads || []).find(row => row.head === route.head);
        const canStart = !!hub && slot?.state === 'ready' && head?.presence === false
          && head?.ace_driven === true
          && ['standby', 'idle', 'complete', 'cancelled'].includes(state.print_state)
          && (state.mode !== 'multi' || route.slot === route.head);
        const button = make('button', w.start);
        button.type = 'button'; button.disabled = requestBusy || !canStart;
        button.addEventListener('click', () => {
          if (window.confirm(w.confirmStart)) post({action:'start', ...route});
        });
        roots.calibrationControls.append(button);
        const configured = state.configured?.[route.jack]?.[route.slot];
        if (configured?.calibrated) {
          const verify = make('button', w.verifySaved);
          verify.type = 'button'; verify.disabled = requestBusy || !canStart;
          verify.addEventListener('click', () => {
            if (window.confirm(w.confirmVerify)) post({action:'verify_saved', ...route,
              session_id:c.session_id});
          });
          roots.calibrationControls.append(verify);
        }
      }
      if (c.state !== 'idle') {
        if (Number(c.tip_position_mm || 0) > 0) action(w.home, 'home');
        else action(w.reset, 'reset', {}, w.resetConfirm);
      }
      return;
    }
    if (c.state === 'prepared') action(w.feed, 'feed');
    if (['at_sensor','retract_ready'].includes(c.state)) {
      action(w.retract10, 'retract', {length:10});
      action(w.retract50, 'retract', {length:50});
      action(w.retract100, 'retract', {length:100});
      if (Number(c.commanded_retract_mm || 0) > 0) {
        if (Number(c.commanded_retract_mm) >= 5)
          action(lang() === 'en' ? 'Feed 5 mm toward head' : '向喷头微调进料 5 mm',
            'feed_jog', {length:5});
        action(w.mark, 'mark_swap');
      }
    }
    if (c.state === 'swap_marked') {
      action(w.returnPark, 'return_park');
      action(lang() === 'en' ? 'Undo Y mark' : '撤销 Y 标记', 'mark_undo');
    }
    if (c.state === 'complete') {
      action(w.verify, 'verify_start', {}, w.confirmVerify);
      action(w.apply, 'apply', {scope:roots.calScope.value}, w.confirmApply);
      action(w.reset, 'reset', {}, w.resetConfirm);
    }
    if (c.state === 'verified') {
      action(w.apply, 'apply', {scope:roots.calScope.value}, w.confirmApply);
      action(w.reset, 'reset', {}, w.resetConfirm);
    }
    if (c.state === 'verify_toolhead_adjust') {
      action(w.jogMinus, 'verify_jog', {length:-2});
      action(w.jogPlus, 'verify_jog', {length:2});
      action(w.cancel, 'cancel');
    }
    if (c.state === 'verify_toolhead') {
      action(w.verifyContinue, 'verify_continue');
      action(w.cancel, 'cancel');
    }
    if (c.state === 'verify_splitter') {
      action(lang() === 'en' ? 'Retract another 5 mm past Y' : '向 ACE 再回撤 5 mm',
        'verify_hub_jog', {length:5});
      action(lang() === 'en' ? 'Retract another 10 mm past Y' : '向 ACE 再回撤 10 mm',
        'verify_hub_jog', {length:10});
      action(w.verifyContinue, 'verify_continue');
      action(w.cancel, 'cancel');
    }
    if (['prepared','at_sensor','retract_ready','swap_marked'].includes(c.state)) action(w.cancel, 'cancel');
    if (!roots.calibrationControls.childElementCount && !requestBusy) {
      roots.calibrationControls.append(make('p', w.tip));
    }
  }

  roots.language.addEventListener('change', render);
  routeControls.forEach(control => control.addEventListener('change', render));
  async function refresh() {
    if (refreshInFlight || stopped || tab !== 'calibration') return;
    refreshInFlight = true;
    clearTimeout(timer);
    try {
      const response = await fetch(calibrationApi, {headers:requestHeaders(), cache:'no-store',
        signal:AbortSignal.timeout(4000)});
      if (!response.ok) throw new Error('HTTP ' + response.status);
      state = await response.json();
      if (state.schema !== 1) state = {health:'unavailable'};
    } catch (e) {
      state = {health:'unavailable', error:e?.message || word('unavailable')};
    } finally {
      refreshInFlight = false;
    }
    render();
    if (!stopped && tab === 'calibration') timer = setTimeout(refresh,
      state?.calibration && !CALIBRATION_DONE.has(state.calibration.state) ? 650 : 1500);
  }
  const CALIBRATION_DONE = new Set(['idle','complete','verified','cancelled','failed']);
  addEventListener('pagehide', () => { stopped = true; clearTimeout(timer); });
  addEventListener('pageshow', event => {
    if (!event.persisted) return;
    stopped = false; state = null; render(); refresh();
  });
  render();
  refresh();
  return {setTab, refresh};
}
