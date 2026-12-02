import { t } from './i18n.js';
// Fictional values for the public, read-only U1 console demonstration.
const version = '2.1.2-233-1902.38';
const filename = '3DBenchy.gcode';

const spools = [
  [['PLA', '#e8b83b'], ['PLA', '#2a91aa'], ['PETG', '#f5f1e8'], ['PLA', '#b34d52']],
  [['PLA', '#d78247'], ['PLA', '#8266be'], ['PLA', '#69a27c'], ['PETG', '#46596e']],
  [['PETG', '#cc7987'], ['PLA', '#eef3f5'], ['PLA', '#56a3d7'], ['ASA', '#50504e']],
  [['PLA', '#67a894'], ['PETG', '#b9a363'], ['PLA', '#d3c5e2'], ['PLA', '#dc9279']],
];
const aces = spools.map((slots, idx) => ({
  idx,
  label: 'ACE ' + (idx + 1),
  unit_key: 'uid:demo-ace-' + (idx + 1),
  unit_name: 'J' + (idx + 1),
  connected: true,
  model: 'ACE 2 Pro',
  protocol: 'ace2k',
  firmware: '0.17.0-r2',
  has_dryer: true,
  has_humidity: true,
  humidity: [33, 24, 36, 31][idx],
  temp: [28, 47, 27, 29][idx],
  dryer_max_temp: 65,
  dry_rotation_supported: true,
  dry_rotation_enabled: idx === 1,
  auto_dry: {enabled: idx === 1, temp: 50, rh_start: 45, rh_end: 25},
  dryer: idx === 1
    ? {status: 'drying', state: 'keeping', target_temp: 50, remain_time: 5100}
    : {status: 'idle', state: 'idle'},
  slots: slots.map(([material, color], slot) => ({
    idx: slot, color, material, state: 'ready',
  })),
}));
const toolheads = aces.map(({idx}, head) => ({
  idx: head, ace: idx, slot: head, head_source_known: true, filament_at_extruder: true,
}));

const hull = [[1, 14], [8, 3], [22, 0], [51, 1], [60, 7], [60, 23], [52, 29], [20, 30], [8, 25]];
const objects = [[59, 94], [151, 145]].map(([x, y], index) => ({
  name: '3DBenchy.stl_id_0_copy_' + index,
  center: [x + 30, y + 15],
  polygon: hull.map(([dx, dy]) => [x + dx, y + dy]),
}));
const machineStatus = {
  webhooks: {state: 'ready'},
  print_stats: {
    state: 'printing', filename, print_duration: 912, total_duration: 966,
    filament_used: 2380, info: {current_layer: 76, total_layer: 200},
  },
  display_status: {progress: 0.38, message: t('正在打印外壁', "Printing outer wall")},
  virtual_sdcard: {progress: 0.38, file_position: 748600, file_size: 1970000},
  exclude_object: {objects, excluded_objects: [], current_object: objects[0].name},
  toolhead: {extruder: 'extruder', position: [94.2, 109.8, 15.2, 0], homed_axes: 'xyz'},
  heater_bed: {temperature: 60, target: 60},
  extruder: {temperature: 218.7, target: 220},
  extruder1: {temperature: 151.3, target: 150},
  extruder2: {temperature: 149.8, target: 150},
  extruder3: {temperature: 150.1, target: 150},
};
const heaterLimits = {heater_bed: {max_temp: 100}};
for (const heater of ['extruder', 'extruder1', 'extruder2', 'extruder3']) {
  heaterLimits[heater] = {max_temp: 300};
}

const onOffOptions = [{value: 'off', label: t('关闭', "Off")}, {value: 'on', label: t('开启', "On")}];
const paxxSettings = {
  available: true,
  groups: [
    {id: 'printing', label: t('打印设置', "Print settings")},
    {id: 'interface', label: t('屏幕与界面', "Screen and interface")},
    {id: 'camera', label: t('摄像头', "Camera")},
  ],
  settings: [
    {id: 'bed_mesh', group: 'printing', label: t('打印前强制床网调平', "Force bed mesh before printing"), current: 'off', options: onOffOptions},
    {id: 'display_sleep', group: 'interface', label: t('屏幕休眠', "Screen sleep"), current: 'on', options: onOffOptions},
    {id: 'recording', group: 'camera', label: t('打印录像', "Print recording"), current: 'off', options: onOffOptions},
  ],
};
const multiAceSettings = {
  sha1: 'demo-config-revision',
  klipper_connected: true,
  mode: 'multi',
  language: 'zh',
  heads: toolheads.map(({idx, ace}) => ({
    idx, name: t('喷头 ', "Toolhead ") + (idx + 1), ace_index: ace, manual: false, feeder: false, bg_enabled: true,
  })),
  aces,
  groups: [
    {
      id: 'mode_wiring', title: t('模式、驱动与界面', "Mode, drivers and interface"), description: t('ACE 与喷头连接方式', "ACE and toolhead routing"),
      items: [{
        key: 'mode', section: 'live', group: 'mode_wiring', label: t('MultiACE 运行模式', "MultiACE mode"),
        type: 'select', value: 'multi', effect: 'live',
        options: [{value: 'normal', label: 'Normal'}, {value: 'multi', label: 'Multi'}],
      }],
    },
    {
      id: 'purge_swap', title: t('冲刷、换料与速度长度', "Purging, filament changes and feed settings"), description: t('进退料参数与换料设置', "Feed, retraction and filament change settings"),
      items: [{
        key: 'feed_speed', section: 'ace', group: 'purge_swap', label: t('进料速度', "Feed speed"),
        type: 'int', value: 60, min: 10, max: 120, step: 5, unit: 'mm/s', effect: 'restart',
      }],
    },
    {id: 'dryer', title: t('烘干与温度保护', "Drying and temperature protection"), items: []},
  ],
  bg_swap: {available: true, version: '1.0', mode: 'full', enabled_heads: [0, 1, 2, 3]},
  tipform: {supported: true, mode: 'stock', tables: {}},
  preflight: {max_copies: 1, copies_strict: false},
  spoolman: {mode: 'local', url: '', auto_sync: false},
  orca: {airprint: true},
  snapshots: {items: [], head_items: []},
};

const aceFwStatus = {state: 'idle', msg: t('演示模式', "Demo mode"), error: '', log: []};
const fixtures = {
  '/multiace/api/state': {aces, toolheads, mode: 'multi', printer_state: 'printing'},
  '/multiace/api/print-control': {
    state: 'printing', speed_factor: 100, extrude_factor: 100, fan: 75, enclosure: {temp: 31},
  },
  '/multiace/api/webcam/info': {available: false},
  '/multiace/api/materials': {materials: ['PLA', 'PETG', 'ASA', 'TPU']},
  '/multiace/api/queue': {queue: [{id: 'demo-1', filename: 'Cable-Clip.gcode', changes: []}]},
  '/multiace/api/history': {jobs: [
    {filename: 'Tolerance-Test.gcode', status: 'completed'},
    {filename: 'Toolhead-Alignment.gcode', status: 'completed'},
  ]},
  '/multiace/api/settings/catalog': multiAceSettings,
  '/multiace/api/config': {
    content: '[ace]\nfeed_speed: 60\nretract_speed: 55\ndryer_temp: 50\ndryer_duration: 120\n',
    sha1: 'demo-config-revision',
  },
  '/multiace/api/spoolman/ping': {ok: false, message: t('演示中未连接耗材库', "Spool library unavailable in the demo")},
  '/multiace/api/acefw/catalog': {
    units: aces, custom_builds: [], upstream_builds: [], version_comparison: [],
    staged: {}, flash_status: aceFwStatus, calibrations: [],
  },
  '/multiace/api/acefw/status': aceFwStatus,
  '/u1/device/firmware/settings': paxxSettings,
  '/u1/device/firmware/files': {files: []},
  '/u1/device/firmware/status': {state: 'idle', pct: 0, current_version: version, msg: t('演示模式', "Demo mode")},
  '/u1/device/system/actions': {available: true, actions: []},
  '/u1/device/system/overview': {
    available: true, current_version: version, build_version: '1902.38',
    active_slot: 'A', kernel: '5.10.160', uptime: t('2 小时 16 分钟', "2 hours 16 minutes"),
    status: {
      version: {
        title: t('系统信息', "System information"), hidden: false, items: [
          {label: t('基础固件', "Base firmware"), value: '2.1.2'},
          {label: 'MultiACE', value: '1.94'},
          {label: t('在线 ACE', "ACE units online"), value: '4 / 4'},
        ],
      },
    },
  },
};

export function demoData(path) {
  const [route, query] = path.split('?', 2);
  if (route === '/printer/objects/query') {
    const params = new URLSearchParams(query);
    let status = machineStatus;
    if (params.has('configfile')) status = {configfile: {settings: heaterLimits}};
    if (params.get('ace') === 'material_batch_tasks') status = {ace: {material_batch_tasks: []}};
    return {result: {status, eventtime: 1800}};
  }
  if (route === '/server/files/metadata') {
    if (new URLSearchParams(query).get('filename') !== filename) return undefined;
    return {result: {
      estimated_time: 2400, layer_count: 200,
      thumbnails: [{relative_path: 'thumbs/3DBenchy.png', width: 480}],
    }};
  }
  return Object.hasOwn(fixtures, route) ? fixtures[route] : undefined;
}
