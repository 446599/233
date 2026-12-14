"""One read-only material snapshot for 233 Screen and Web."""
import math
import re

SCHEMA = 1
OBJECTS = ('ace', 'filament_feed left', 'filament_feed right', 'print_stats')
JACKS = ('J1', 'J2', 'J3', 'J4')
GATES = ('empty', 'ready', 'loading', 'unloading', 'error', 'feeding', 'assist')
HEAD_COLOR = re.compile(r"#?([A-Fa-f0-9]{6})")
SERIAL = re.compile(r'(?:/dev/serial/by-path/)?([A-Za-z0-9_.:+-]+)')


def as_dict(value):
    return value if isinstance(value, dict) else {}


def dictionaries(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def index(value):
    return value if type(value) is int and value >= 0 else None


def text(value):
    return value if isinstance(value, str) else ''


def boolean(value):
    return value if type(value) is bool else None


def serial_path(value):
    # devices[].path is a basename in upstream; aces[].serial_path is full.
    # ttyUSB aliases, by-id and chain addresses cannot identify a Hub jack.
    match = SERIAL.fullmatch(text(value))
    if match and not match[1].startswith('tty') and match[1] not in ('.', '..'):
        return match[1]
    return None


def hub_config(config):
    source = config.get('hub_ports', {}) if isinstance(config, dict) else None
    if not isinstance(source, dict) or set(source) - set(JACKS):
        raise ValueError('hub_ports must be an object with J1 through J4')
    ports = {}
    for jack, path in source.items():
        if not isinstance(path, str) or not path.startswith('/dev/serial/by-path/'):
            raise ValueError(jack + ': expected a full /dev/serial/by-path/ path')
        normalized = serial_path(path)
        if not normalized or normalized in ports.values():
            raise ValueError(jack + ': invalid or duplicate Hub path')
        ports[jack] = normalized
    return ports


def color(raw, declared):
    if (isinstance(raw, list) and len(raw) == 3
            and all(type(v) is int and 0 <= v <= 255 for v in raw)
            and (any(raw) or declared)):
        return '#%02x%02x%02x' % tuple(raw)
    return None


def slot_view(unit, n, eject_locked=False):
    gates = unit.get('gate_status')
    gate = index(gates[n]) if isinstance(gates, list) and n < len(gates) else None
    if as_dict(unit.get('caps')).get('presence_sensor') is False:
        state = 'no_sensor'
    else:
        state = GATES[gate] if gate is not None and gate < len(GATES) else 'unknown'
    slots = [slot for slot in dictionaries(unit.get('slots')) if index(slot.get('index')) == n]
    raw = slots[0] if len(slots) == 1 else {}
    material = text(raw.get('material'))
    rfid = {'rfid': index(raw.get('rfid'))}
    rfid.update({key: text(raw.get(key)) for key in ('uid', 'tag_format', 'ident_src')})
    return {'slot': n, 'state': state, 'material': material,
            'color': color(raw.get('color'), bool(material)),
            'rfid': rfid,
            'eject_locked': eject_locked,
            'loaded_heads': []}


def fresh_eventtime(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


class MaterialView:
    def __init__(self, ports):
        self.ports = ports
        self.routes = {}  # In-memory observations only. Never record motion locks.

    def snapshot(self, status=None, health='unavailable'):
        objects = as_dict(status)
        ace = as_dict(objects.get('ace'))
        print_stats = as_dict(objects.get('print_stats'))
        hubs = {jack: {'jack': jack,
                      'state': ('unknown' if health != 'live' else 'not_detected')
                      if jack in self.ports else 'unconfigured', 'unit': None,
                      'slots': []} for jack in JACKS}
        heads = [{'head': h, 'state': 'unknown', 'presence': None, 'source': None,
                  'color': None, 'material': ''} for h in range(4)]
        view = {'schema': SCHEMA, 'health': health, 'hubs': list(hubs.values()), 'heads': heads}
        if health != 'live':
            return view
        view['print_state'] = text(print_stats.get('state')).lower() or 'unknown'

        by_key = {}
        for entry in dictionaries(ace.get('devices')):
            if entry.get('present') is True and text(entry.get('key')):
                by_key.setdefault(entry['key'], []).append(entry)
        units = dictionaries(ace.get('aces'))
        raw_locks = ace.get('eject_lock', [])
        eject_locks = {text(item) for item in raw_locks} if isinstance(raw_locks, list) else set()
        by_idx = {}
        candidates = {}
        for unit in units:
            idx, key = index(unit.get('idx')), text(unit.get('unit_key'))
            if idx is not None:
                by_idx.setdefault(idx, []).append(unit)
            if unit.get('unit_present') is not True or unit.get('unit_removed') is True or not key:
                continue
            direct = serial_path(unit.get('serial_path'))
            # A chain's virtual path names multiple units on one cable. The
            # four independent RS485 Hub jacks do not represent such a chain.
            if '@' in text(unit.get('serial_path')):
                continue
            paths = {p for item in by_key.get(key, ())
                     if not item.get('removed') and (p := serial_path(item.get('path')))}
            if direct:
                paths.add(direct)
            for path in paths:
                candidates.setdefault(path, []).append((unit, len(paths) == 1))

        connected = {}
        for jack, path in self.ports.items():
            found = candidates.get(path, [])
            if not found:
                # A physically detected but unassigned device is not online.
                if any(serial_path(entry.get('path')) == path and not entry.get('removed')
                       for entries in by_key.values() for entry in entries):
                    hubs[jack]['state'] = 'offline'
                continue
            unit, coherent = found[0]
            idx, key = index(unit.get('idx')), unit['unit_key']
            if (len(found) != 1 or not coherent or len(by_idx.get(idx, ())) != 1
                    or sum(other.get('unit_key') == key and other.get('unit_present') is True
                           and not other.get('unit_removed') for other in units) != 1):
                hubs[jack]['state'] = 'ambiguous'
                continue
            up = unit.get('connected') is True and unit.get('fw_hold') is not True
            caps = as_dict(unit.get('caps'))
            info = {'upstream_index': idx, 'key': key, 'name': text(unit.get('unit_name')),
                    'model': text(unit.get('model')), 'firmware': text(unit.get('firmware')),
                    'has_dryer': bool(caps.get('has_dryer')),
                    'has_decoder': bool(caps.get('has_decoder')),
                    'caps': caps}
            slots = [slot_view(unit, n, '%d_%d' % (idx, n) in eject_locks)
                     for n in range(4)] if up else []
            dryer = as_dict(unit.get('dryer_status'))
            status = text(dryer.get('status'))
            hubs[jack]['dryer'] = {'status': status, 'running': bool(status and status != 'stop'),
                                   'target_temp': dryer.get('target_temp'),
                                   'remain_time': dryer.get('remain_time')}
            hubs[jack].update(state='online' if up else 'offline', unit=info, slots=slots)
            if up:
                connected[idx] = (jack, key, slots)

        loading = as_dict(ace.get('head_loading'))
        sources = as_dict(ace.get('head_source'))
        manual = as_dict(ace.get('head_manual'))
        feeder = as_dict(ace.get('head_feeder'))
        mode = text(ace.get('mode')) or 'multi'
        for h, row in enumerate(heads):
            field = str(h)
            side = as_dict(objects.get(OBJECTS[1 if h < 2 else 2]))
            raw = as_dict(side.get('extruder%d' % h))
            presence = row['presence'] = boolean(raw.get('filament_at_extruder'))
            src = as_dict(sources.get(field))
            row['ace_driven'] = (not manual.get(field, False)
                                 and mode != 'normal'
                                 and not (mode == 'head' and feeder.get(field, False)))
            if not row['ace_driven']:
                self.routes.pop(h, None)
                row['state'] = 'external' if presence is True else ('empty' if presence is False else 'unknown')
                continue
            if loading.get(field) is True:
                self.routes.pop(h, None)
                row['state'] = 'loading'
                continue
            if src.get('load_failed') is True and manual.get(field) is not True and not (
                    ace.get('mode') == 'head' and feeder.get(field) is True):
                row['state'] = 'load_failed'
                continue
            if presence is False:
                self.routes.pop(h, None)
                row['state'] = 'empty'
                continue
            if presence is not True:
                continue
            row['state'] = 'source_unknown'
            if manual.get(field) is True or (ace.get('mode') == 'head' and feeder.get(field) is True):
                self.routes.pop(h, None)
                row['state'] = 'external'
                continue
            if loading.get(field) is not False or src.get('gate_empty') is True:
                continue
            idx, n = index(src.get('ace_index')), index(src.get('slot'))
            if idx not in connected or n not in range(4):
                continue
            jack, key, slots = connected[idx]
            # If a head stayed occupied as its index was reassigned, the
            # previous route cannot certify the new physical unit. A new
            # observed load or empty head lets the source be established anew.
            previous = self.routes.setdefault(h, (key, n))
            if previous != (key, n):
                continue
            slot = slots[n]
            slot['loaded_heads'].append(h)
            captured_color = HEAD_COLOR.fullmatch(text(src.get('color')))
            row.update(state='loaded', source={'jack': jack, 'slot': n},
                       color=slot['color'] or ('#' + captured_color[1].lower() if captured_color else None),
                       material=slot['material'] or text(src.get('type')))
        return view
