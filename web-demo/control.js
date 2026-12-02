import { t } from './i18n.js';
import { createPrintDetails, printObjects } from './print-details.js';
import { createCameraCard, createMonitorMedia } from './monitor-media.js';

// U1 operator panels. All displayed temperatures, routes and jobs are read back
// from the printer. Browsing a tool only changes the local selection.
const apiBase = '/multiace/api';
const heaters = ['extruder', 'extruder1', 'extruder2', 'extruder3'];
const machineQuery = '/printer/objects/query?' + printObjects + '&toolhead=position,homed_axes,extruder&heater_bed=temperature,target&'
  + heaters.map(name => name + '=temperature,target').join('&');
const jobNames = {standby:t('待机', "Standby"), printing:t('打印中', "Printing"), paused:t('已暂停', "Paused"), complete:t('打印完成', "Print complete"), cancelled:t('已取消', "Canceled"), error:t('打印错误', "Print error")};
const numeric = value => typeof value === 'number' && Number.isFinite(value);
const deg = value => numeric(value) ? Math.round(value) + ' °C' : '—';
const readStatus = response => response?.result?.status || {};

function node(tag, cls, message) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (message != null) item.textContent = message;
  return item;
}
function button(label, callback, cls = '') {
  const item = node('button', cls, label);
  item.type = 'button';
  item.addEventListener('click', callback);
  return item;
}
function card(title) {
  const box = node('section', 'card op-card');
  box.append(node('h3', '', title));
  return box;
}
function appendRow(box, ...children) {
  const row = node('div', 'row op-row');
  row.append(...children);
  box.append(row);
  return row;
}
function labelValue(box, label, value) {
  const stat = node('div', 'op-stat');
  stat.append(node('small', 'muted', label), value);
  box.append(stat);
}
function controlPanel(ctx, overview) {
  const pane = node('div', 'u1-operator');
  const style = node('style');
  style.textContent = `
    .u1-operator{display:grid;gap:14px}.op-section{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr))}
    .op-heads{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.op-heads button{min-width:0;display:grid;gap:7px;text-align:left;padding:12px 10px;align-content:start}
    .op-heads [aria-pressed=true]{outline:2px solid #b58200;outline-offset:-2px}.op-heads button strong{font-size:clamp(16px,2vw,25px);line-height:1.2}
    .op-heads small,.op-stat small{display:block}.op-heads .op-route{font-size:12px;overflow-wrap:anywhere}.op-stats{display:flex;flex-wrap:wrap;gap:10px 24px}
    .op-card h3{margin:0 0 12px}.op-card p{margin:6px 0}.op-card progress{width:100%;height:8px;accent-color:#d59c00}.op-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0 0}
    .op-card input[type=number]{width:7em;max-width:100%;padding:7px}.op-row label{display:flex;gap:6px;align-items:center}
    .op-stat{min-width:64px}
    @media(max-width:460px){.op-heads button{padding:9px 6px}.op-heads{gap:4px}.op-heads .op-head-label{font-size:12px}}
  `;
  pane.append(style);
  ctx.root.replaceChildren(pane);
  const stateText = node('p','muted',t('正在读取打印机状态…', "Reading printer status…"));
  stateText.setAttribute('role','status');
  pane.append(stateText);
  const headPanel = card(t('喷头', "Toolheads"));
  const heads = node('div','op-heads');
  let selected = Number.isInteger(ctx.head) && ctx.head >= 0 && ctx.head < 4 ? ctx.head : 0;
  let machine = {}, machineTime, printControl = null, routes = null, cfg = {};
  let closed = false, pending = false, busy = false, poll = 0, revision = 0;
  const views = [];
  const enabled = [];
  const onUpdate = fn => views.push(fn);
  const ready = () => machine.webhooks?.state === 'ready';
  const job = () => machine.print_stats || {};
  const validJob = () => Object.prototype.hasOwnProperty.call(jobNames, job().state);

  function update() {
    if (closed) return;
    for (const fn of views) fn();
    for (const [element, allowed] of enabled) element.disabled = busy || !allowed();
  }
  async function readMachine() {
    try {
      const data = await ctx.api(machineQuery, {signal:ctx.signal});
      machine = readStatus(data);
      machineTime = data.result?.eventtime;
    } catch (error) { machine = {}; machineTime = undefined; throw error; }
  }
  async function refresh() {
    if (closed || busy || pending) return;
    pending = true;
    const version = revision;
    const options = {signal:ctx.signal};
    const [core, ctl, ace, config] = await Promise.allSettled([
      ctx.api(machineQuery, options), ctx.api(apiBase + '/print-control', options),
      ctx.api(apiBase + '/state', options),
      Object.keys(cfg).length || overview ? Promise.resolve(null) : ctx.api('/printer/objects/query?configfile=settings', options)
    ]);
    pending = false;
    if (closed || busy) return;
    if (revision !== version) { void refresh(); return; }
    machine = core.status === 'fulfilled' ? readStatus(core.value) : {};
    machineTime = core.status === 'fulfilled' ? core.value.result?.eventtime : undefined;
    printControl = ctl.status === 'fulfilled' && typeof ctl.value?.state === 'string' ? ctl.value : null;
    routes = ace.status === 'fulfilled' && Array.isArray(ace.value?.toolheads) ? ace.value : null;
    if (config.status === 'fulfilled' && config.value) cfg = readStatus(config.value).configfile?.settings || {};
    update();
  }
  async function execute(allowed, send, confirmText) {
    if (closed || busy || !allowed()) return;
    busy = true;
    revision++;
    update();
    try {
      if (confirmText && !(await ctx.confirm(confirmText))) return;
      if (closed) return;
      await readMachine();
      if (closed) return;
      if (!allowed()) throw new Error(t('设备状态已变化，请核对后重试。', "The printer status changed. Check it and try again."));
      const result = await send();
      if (result?.ok === false) throw new Error(result.detail || t('设备拒绝了操作', "The printer rejected the operation."));
      if (!closed) ctx.notice(result?.queued ? t('命令已排队，请等待设备执行。', "Command queued. Waiting for the printer.") : t('命令已提交，正在读取设备状态。', "Command sent. Reading printer status."));
    } catch (error) {
      if (!closed) ctx.notice(error.message || String(error));
    } finally {
      busy = false;
      if (!closed) { update(); void refresh(); }
    }
  }
  function action(label, allowed, send, confirmText, cls) {
    const b = button(label, () => execute(allowed, send, confirmText), cls);
    b.disabled = true;
    enabled.push([b, allowed]);
    return b;
  }
  function verb(name, value) {
    return ctx.api(apiBase + '/print-control', {method:'POST', body:{verb:name,...(value == null ? {} : {value})}});
  }

  onUpdate(() => {
    const state = machine.webhooks?.state;
    const online = routes?.aces?.filter(a => a.connected === true).length ?? 0;
    stateText.textContent = !state ? t('无法读取打印机状态，请检查连接。', "Could not read printer status. Check the connection.")
      : state !== 'ready' ? t('Klipper 状态 · ', "Klipper status · ") + state
      : t('模拟打印机就绪', "Simulated printer ready") + (routes ? t(` · ACE 在线 ${online} 台`, ` · ${online} ACE units online`) : t(' · 暂无 ACE 数据', " · No ACE data"));
  });
  heaters.forEach((name, index) => {
    const select = button('', () => {
      if (busy) return;
      selected = index;
      ctx.head = index;
      if (overview) ctx.open('control');
      else { nozzleInput.value = ''; update(); }
    });
    const title = node('span','op-head-label', t('喷头 ', "Toolhead ") + (index+1));
    const temp = node('strong');
    const route = node('span','muted op-route');
    select.append(title, temp, route);
    heads.append(select);
    onUpdate(() => {
      const lane = routes?.toolheads?.find(h => h.idx === index);
      select.disabled = busy;
      select.setAttribute('aria-pressed', String(!overview && index === selected));
      temp.textContent = deg(machine[name]?.temperature);
      if (lane?.filament_at_extruder === false) route.textContent = t('喷头空载', "Toolhead empty");
      else if (lane?.head_source_known === true && Number.isInteger(lane.ace) && Number.isInteger(lane.slot))
        route.textContent = 'ACE ' + (lane.ace+1) + t(' · 槽 ', " · Slot ") + (lane.slot+1);
      else route.textContent = lane?.manual ? t('手动供料', "Manual feed") : lane?.feeder ? t('侧边供料', "Side feed") : t('来源待确认', "Source unknown");
    });
  });
  headPanel.append(heads);
  const columns = node('div','op-section');
  const printCard = card(t('打印任务', "Print job"));
  const printDetails = createPrintDetails(ctx, {showTune:overview});
  printCard.append(printDetails.root);
  onUpdate(() => printDetails.update(machine, machineTime));
  appendRow(printCard, button(t('文件与打印预检', "Files and print preflight"), () => ctx.open('jobs')));
  if (overview) pane.append(printCard, createMonitorMedia(ctx), headPanel, columns);
  else {
    pane.append(headPanel, columns);
    columns.append(printCard);
  }

  const temperature = card(t('机内温度', "Printer temperatures"));
  const stats = node('div','op-stats');
  const bedValue = node('b'), chamber = node('b'), mounted = node('b');
  labelValue(stats,t('热床 / 目标', "Bed / target"),bedValue); labelValue(stats,t('腔体', "Chamber"),chamber); labelValue(stats,t('当前挤出机', "Active extruder"),mounted);
  temperature.append(stats);
  columns.append(temperature);
  onUpdate(() => {
    bedValue.textContent = deg(machine.heater_bed?.temperature) + ' / ' + deg(machine.heater_bed?.target);
    chamber.textContent = deg(printControl?.enclosure?.temp);
    const i = heaters.indexOf(machine.toolhead?.extruder);
    mounted.textContent = i === -1 ? '—' : t('喷头 ', "Toolhead ") + (i+1);
  });

  let nozzleInput;
  if (!overview) {
    const heat = card(t('温度设定', "Temperature settings"));
    function temperatureRow(bed) {
      const label = node('label');
      const text = node('span');
      const input = node('input');
      input.type = 'number'; input.min = '0'; input.step = '1';
      input.inputMode = 'numeric';
      if (!bed) nozzleInput = input;
      label.append(text, input, document.createTextNode(' °C'));
      const heater = () => bed ? 'heater_bed' : heaters[selected];
      const limit = () => Number(cfg[heater()]?.max_temp);
      const can = () => ready() && validJob() && numeric(machine[heater()]?.temperature) && Number.isFinite(limit()) && limit() > 0;
      const set = button(t('应用', "Apply"), () => {
        const id = heater();
        const target = input.valueAsNumber;
        if (!Number.isInteger(target) || target < 0 || target > limit()) {
          ctx.notice(t(`请输入 0 至 ${limit()} 的整数温度。`, `Enter a whole number from 0 to ${limit()} °C.`)); return;
        }
        void execute(() => can() && heater() === id && target <= limit(), () =>
          ctx.api('/printer/gcode/script', {method:'POST',body:{script:'SET_HEATER_TEMPERATURE HEATER=' + id + ' TARGET=' + target}}));
      });
      enabled.push([set, can]);
      onUpdate(() => {
        text.textContent = bed ? t('热床', "Bed") : t('喷头 ', "Toolhead ") + (selected+1);
        const target = machine[heater()]?.target;
        input.placeholder = numeric(target) ? String(Math.round(target)) : '—';
        if (Number.isFinite(limit())) input.max = String(limit());
        else input.removeAttribute('max');
        input.disabled = busy || !can();
      });
      appendRow(heat, label, set);
    }
    temperatureRow(false);
    temperatureRow(true);
    columns.append(heat);

    const movement = card(t('移动与喷头操作', "Motion and toolhead controls"));
    const xyz = node('p','muted');
    movement.append(xyz);
    onUpdate(() => {
      const pos = machine.toolhead?.position;
      xyz.textContent = Array.isArray(pos) && pos.slice(0,3).length === 3 && pos.slice(0,3).every(numeric)
        ? ['X','Y','Z'].map((a,i) => a + ' ' + pos[i].toFixed(1)).join('   ') + ' mm'
        : t('位置未读取', "Position unavailable");
    });
    appendRow(movement, button(t('机身控制 · 移动、取放喷头与挤出', "Printer screen · Motion, tool changes and extrusion"), () => ctx.open('screen')));
    movement.append(node('p','muted',t('取放喷头或手动挤出时，请在机身控制画面中确认目标喷头。', "Confirm the target toolhead on the printer screen before changing tools or extruding manually.")));
    columns.append(movement);
    const tuning = card(t('打印调节', "Print tuning"));
    for (const [name,label,statusKey,min,max] of [
      ['speed',t('速度', "Speed"),'speed_factor',25,300], ['flow',t('流量', "Flow"),'extrude_factor',75,125], ['fan',t('部件风扇', "Part-cooling fan"),'fan',0,100]
    ]) {
      const tag = node('label','',label);
      const input = node('input');
      input.type = 'number'; input.step='1'; input.min=String(min); input.max=String(max);
      tag.append(input, document.createTextNode(' %'));
      const can = () => ready() && validJob() && numeric(printControl?.[statusKey]);
      const b = button(t('应用', "Apply"), () => {
        const value = input.valueAsNumber;
        if (!Number.isInteger(value) || value < min || value > max) {ctx.notice(t(`请输入 ${min} 至 ${max} 的整数百分比。`, `Enter a whole percentage from ${min} to ${max}.`)); return;}
        void execute(can, () => verb(name,value));
      });
      enabled.push([b,can]);
      onUpdate(() => {input.disabled = busy || !can(); input.placeholder = numeric(printControl?.[statusKey]) ? String(printControl[statusKey]) : '—';});
      appendRow(tuning,tag,b);
    }
    columns.append(tuning);
  }

  if (!overview) columns.append(createCameraCard(ctx, false));
  ctx.onCleanup(() => { closed = true; clearInterval(poll); });
  update();
  void refresh();
  poll = setInterval(() => { if (!document.hidden) void refresh(); },4000);
}

export function mountOverview(ctx) { controlPanel(ctx, true); }
export function mountControl(ctx) { controlPanel(ctx, false); }
