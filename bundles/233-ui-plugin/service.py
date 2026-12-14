#!/usr/bin/env python3
"""Loopback status and action endpoints for the 233 UI."""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep, time
from urllib.parse import quote

from status_model import (OBJECTS, MaterialView, as_dict, fresh_eventtime,
                          hub_config)

QUERY = '/printer/objects/query?' + '&'.join(quote(name) for name in OBJECTS)
ENDPOINT = '/v1/material'
ACTION_ENDPOINT = '/v1/action'
ACTION_STATUS_ENDPOINT = '/v1/action/status'
CALIBRATION_ENDPOINT = '/v1/calibration'
CALIBRATION_ACTION_ENDPOINT = '/v1/calibration/action'
MAX_BODY = 1024 * 1024
CACHE_SECONDS = 1.0
CALIBRATION_MOVING = {
    'feeding', 'retracting', 'returning', 'feed_jogging', 'homing',
    'verifying_feed', 'verifying_splitter', 'verifying_return',
    'verify_toolhead_adjusting', 'verify_splitter_adjusting',
}
IDLE_PRINT_STATES = {'standby', 'idle', 'complete', 'cancelled'}
CALIBRATION_PARKED = {'idle', 'complete', 'verified'}
CALIBRATION_ACTIONS = {
    'feed', 'retract', 'feed_jog', 'mark_swap', 'mark_undo', 'stop',
    'resume', 'home', 'verify_hub_jog', 'return_park', 'verify_start',
    'verify_continue', 'verify_pause', 'verify_resume', 'verify_jog',
    'cancel', 'reset',
}


def query_moonraker(port):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=1.5)
    try:
        conn.request('GET', QUERY, headers={'Accept': 'application/json'})
        reply = conn.getresponse()
        if reply.status != 200:
            raise OSError('Moonraker status %d' % reply.status)
        body = reply.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            raise ValueError('Moonraker response too large')
        return as_dict(as_dict(json.loads(body)).get('result'))
    finally:
        conn.close()


def post_moonraker_gcode(port, script):
    payload = json.dumps({'script': script}).encode('utf-8')
    # Moonraker keeps /printer/gcode/script open until the macro completes.
    # This call runs in ActionController's worker, so it may wait for a real
    # feed/unload without blocking the UI request itself.
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=300.0)
    try:
        conn.request('POST', '/printer/gcode/script', body=payload,
                     headers={'Accept': 'application/json',
                              'Content-Type': 'application/json'})
        reply = conn.getresponse()
        body = reply.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            raise ValueError('Moonraker response too large')
        if reply.status < 200 or reply.status >= 300:
            try:
                detail = as_dict(json.loads(body)).get('error', '')
            except (ValueError, TypeError):
                detail = body.decode('utf-8', 'replace')[:240]
            raise OSError('Moonraker rejected command: %s' % (detail or reply.status))
        return as_dict(json.loads(body)) if body else {}
    finally:
        conn.close()


class Reader:
    def __init__(self, ports, query, clock=monotonic):
        self.view = MaterialView(ports)
        self.query = query
        self.clock = clock
        self.lock = Lock()
        self.last = None
        self.raw_status = None
        self.updated = float('-inf')

    def read(self, force=False):
        with self.lock:
            if not force and self.clock() - self.updated < CACHE_SECONDS:
                return self.last
            try:
                result = self.query()
                if not fresh_eventtime(result.get('eventtime')):
                    raise ValueError('Moonraker snapshot has no eventtime')
                status = as_dict(result.get('status'))
            except (OSError, ValueError, http.client.HTTPException):
                self.raw_status = None
                snapshot = self.view.snapshot()
            else:
                self.raw_status = status
                ace = as_dict(status.get('ace'))
                if not ace:
                    snapshot = self.view.snapshot(health='no_provider')
                elif (type(ace.get('api_version')) is not int or ace['api_version'] != 1
                      or not isinstance(ace.get('aces'), list)):
                    snapshot = self.view.snapshot(health='unsupported')
                else:
                    snapshot = self.view.snapshot(status, 'live')
                    snapshot['calibration'] = as_dict(ace.get('calibration'))
            self.updated = self.clock()
            self.last = snapshot
            return snapshot

    def provider_status(self, force=False):
        self.read(force=force)
        with self.lock:
            return self.raw_status


class ActionError(ValueError):
    """A user-fixable action refusal with a stable HTTP status."""

    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def _number(value, name, maximum):
    if type(value) is not int or value < 0 or value > maximum:
        raise ActionError('%s must be an integer from 0 to %d' % (name, maximum), 400)
    return value


def _unit(snapshot, jack):
    if not isinstance(jack, str) or jack not in {'J1', 'J2', 'J3', 'J4'}:
        raise ActionError('jack must be J1, J2, J3 or J4', 400)
    unit = next((row for row in snapshot.get('hubs', [])
                 if row.get('jack') == jack), None)
    if not unit or unit.get('state') != 'online' or not unit.get('unit'):
        raise ActionError('%s is not online' % jack)
    return unit


def _unit_slot(unit, slot):
    item = next((row for row in unit.get('slots', []) if row.get('slot') == slot), None)
    if item is None:
        raise ActionError('slot %d is not available' % (slot + 1))
    return item


class MultiACEClient:
    """Call the official local MultiACE web API; never import its provider."""

    def __init__(self, port=7126, timeout=35.0):
        self.port = port
        self.timeout = timeout

    def request(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode('utf-8')
        conn = http.client.HTTPConnection('127.0.0.1', self.port,
                                          timeout=min(self.timeout, 2.0) if method == 'GET' else self.timeout)
        try:
            headers = {'Accept': 'application/json'}
            if body is not None:
                headers['Content-Type'] = 'application/json'
            conn.request(method, path, body=body, headers=headers)
            reply = conn.getresponse()
            data = reply.read(MAX_BODY + 1)
            if len(data) > MAX_BODY:
                raise ActionError('MultiACE response too large', 502)
            try:
                result = json.loads(data) if data else {}
            except (ValueError, TypeError):
                result = {}
            if reply.status < 200 or reply.status >= 300:
                detail = (as_dict(result).get('detail') or
                          as_dict(result).get('error') or
                          data.decode('utf-8', 'replace')[:240] or
                          'HTTP %d' % reply.status)
                raise ActionError('MultiACE: %s' % detail, 409 if reply.status == 409 else 502)
            return as_dict(result)
        except (OSError, http.client.HTTPException) as exc:
            raise ActionError('MultiACE API unavailable: %s' % exc, 502)
        finally:
            conn.close()

    def get_calibration(self):
        return self.request('GET', '/api/calibration')

    def start_calibration(self, payload):
        return self.request('POST', '/api/calibration/start', payload)

    def calibration_action(self, payload):
        return self.request('POST', '/api/calibration/action', payload)

    def get_config(self):
        return self.request('GET', '/api/config')

    def update_config(self, payload):
        return self.request('PUT', '/api/config', payload)


def _calibration_values(calibration, has_decoder):
    """Mirror the official UI's measured-value allowances for ACE lanes."""
    load = calibration.get('load_length_mm')
    swap_base = calibration.get('swap_retract_length_mm')
    retract = calibration.get('retract_length_mm')
    if any(type(value) is not int or value <= 0
           for value in (load, swap_base, retract)):
        raise ActionError('complete the MultiACE route measurement first')
    load_allowance, swap_allowance = ((150, 100) if has_decoder else (200, 150))
    saved = calibration.get('values_source') == 'saved'
    swap = (swap_base if saved else swap_base + swap_allowance)
    swap += max(0, int(calibration.get('verify_hub_extra_mm') or 0))
    if retract <= 10:
        raise ActionError('measured return length is too short to save')
    swap = min(swap, max(swap_base, retract - 10))
    values = {'load_length': load + load_allowance,
              'swap_retract_length': swap,
              'retract_length': retract}
    if not 0 <= values['swap_retract_length'] < values['retract_length']:
        raise ActionError('measured splitter distance is outside the return path')
    return values


def configured_calibration(config, ace, slot):
    """Read the three effective lengths from the official config API model."""
    main = as_dict(config.get('params'))
    own = as_dict(as_dict(config.get('per_ace_params')).get(str(ace)))
    if not own:
        own = as_dict(as_dict(config.get('per_ace_params')).get(ace))
    def length(raw):
        try:
            value = int(str(raw).split('#', 1)[0].strip())
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    values = {}
    for key in ('load_length', 'swap_retract_length', 'retract_length'):
        for raw in (own.get('%s_%d' % (key, slot)), own.get(key), main.get(key)):
            value = length(raw)
            if value is not None:
                values[key] = value
                break
    # Global defaults are not evidence that a route has been calibrated.
    calibrated = all(any(length(own.get(name)) is not None for name in
                        ('%s_%d' % (key, slot), key))
                     for key in ('retract_length', 'swap_retract_length'))
    return {'values': values, 'calibrated': calibrated}


def patch_calibration_config(content, ace, slot, scope, values):
    """Change only the official ACE length keys, preserving other config text."""
    if type(ace) is not int or ace not in range(4) or type(slot) is not int or slot not in range(4):
        raise ActionError('ACE and slot must be 0-3', 400)
    if scope not in ('ace', 'slot'):
        raise ActionError('scope must be ace or slot', 400)
    if set(values) != {'load_length', 'swap_retract_length', 'retract_length'}:
        raise ActionError('invalid calibration values', 400)
    if any(type(value) is not int or value <= 0 for value in values.values()):
        raise ActionError('calibration values must be positive millimetres', 400)
    if not 0 <= values['swap_retract_length'] < values['retract_length']:
        raise ActionError('calibration lengths are inconsistent', 400)
    section = 'ace %d' % ace
    suffix = '_%d' % slot if scope == 'slot' else ''
    changes = {key + suffix: str(value) for key, value in values.items()}
    lines = content.splitlines(keepends=True)
    section_spans = []
    current = None
    for pos, raw in enumerate(lines):
        match = re.match(r'^\s*\[([^]]+)\]\s*(?:[#;].*)?$', raw.rstrip('\r\n'))
        if match:
            if current is not None:
                section_spans.append((current, start, pos))
            current = match.group(1).strip()
            start = pos + 1
    if current is not None:
        section_spans.append((current, start, len(lines)))
    matches = [(start, end) for name, start, end in section_spans if name == section]
    if len(matches) > 1:
        raise ActionError('MultiACE config has duplicate [%s] sections' % section)
    if not matches:
        if lines and not lines[-1].endswith(('\n', '\r')):
            lines[-1] += '\n'
        if lines and lines[-1].strip():
            lines.append('\n')
        lines.extend(['[%s]\n' % section] + [
            '%s: %s\n' % (key, value) for key, value in changes.items()])
        return ''.join(lines)

    start, end = matches[0]
    for key, value in changes.items():
        pattern = re.compile(r'^(\s*)' + re.escape(key) + r'(\s*:\s*)([^#;\r\n]*)(.*)$')
        occurrences = [pos for pos in range(start, end)
                       if pattern.match(lines[pos].rstrip('\r\n'))]
        if len(occurrences) > 1:
            raise ActionError('MultiACE config has duplicate %s in [%s]' % (key, section))
        if occurrences:
            pos = occurrences[0]
            raw = lines[pos]
            newline = '\r\n' if raw.endswith('\r\n') else '\n' if raw.endswith('\n') else ''
            match = pattern.match(raw.rstrip('\r\n'))
            comment = (' ' + match.group(4)) if match.group(4) else ''
            lines[pos] = match.group(1) + key + match.group(2) + value + comment + newline
        else:
            insert = end
            if insert > start and not lines[insert - 1].endswith(('\n', '\r')):
                lines[insert - 1] += '\n'
            lines.insert(insert, '%s: %s\n' % (key, value))
            end += 1
    return ''.join(lines)


class TravelGuard:
    """Observe one plugin-started ACE2K measurement, never historical motion.

    In chunked mode MultiACE 2.00 can charge a short feed as a full chunk.
    Its driver logs rounded motor travel, not a filament encoder reading.
    Stop through the official session API. Never synthesize a position.
    """
    def __init__(self, controller, binding, path, log):
        self.owner = controller
        self.binding = dict(binding)
        self.lock = Lock()
        self.stats = dict(reported_mm=None, retract_mm=None, halted=False, events=0)
        label = path.rsplit('-usb-', 1)[-1]
        if not re.fullmatch(r'\d+:\d+(?:\.\d+)*:\d+\.\d+', label):
            raise ActionError('ACE2K motion report port cannot be identified')
        self.pattern = re.compile(
            r'\[multiACE\] ace2k ' + re.escape(label) +
            r': (feed|retract) lane ' + str(binding['slot']) +
            r' ended \((.+)\) after (\d+) mm$')
        self.log = Path(log)
        try:
            with self.log.open('rb') as stream:
                self.offset = stream.seek(0, 2)
                self.inode = self.log.stat().st_ino
        except OSError as exc:
            raise ActionError('ACE2K motion reports unavailable, feed not started') from exc

    def matches(self, current):
        route = self.binding
        return (current.get('session_id'), current.get('ace'), current.get('slot'),
                current.get('head')) == (route['session_id'], route['upstream_ace'],
                                         route['slot'], route['head'])

    def status(self):
        with self.lock:
            return dict(self.stats)

    def read_events(self):
        stat = self.log.stat()
        if stat.st_ino != self.inode or stat.st_size < self.offset:
            raise OSError('motion log rotated')
        if stat.st_size == self.offset:
            return
        with self.log.open('rb') as stream:
            stream.seek(self.offset)
            for _ in range(256):
                raw = stream.readline(65536)
                if not raw.endswith(b'\n'):
                    if len(raw) == 65536:
                        raise OSError('motion log record too large')
                    break
                self.offset += len(raw)
                match = self.pattern.search(raw.decode('utf-8', 'replace').rstrip())
                if not match:
                    continue
                kind, reason, mm = match.groups()
                field = 'reported_mm' if kind == 'feed' else 'retract_mm'
                with self.lock:
                    self.stats[field] = (self.stats[field] or 0) + int(mm)
                    self.stats['events'] += 1
                    self.stats['last'] = reason
                if reason not in ('done', 'stopped'):
                    return reason

    def interrupt(self, reason):
        with self.lock:
            if self.stats['halted']:
                return
            self.stats.update(halted=True, reason=reason, stop='unconfirmed')
        route = self.binding
        try:
            snapshot = self.owner.reader.read(force=True)
            unit = _unit(snapshot, route['jack'])['unit']
            if (snapshot.get('health') != 'live' or unit['key'] != route['unit_key']
                    or unit['upstream_index'] != route['upstream_ace']):
                return
            current = self.owner.client.get_calibration()
            if self.owner.guard is not self or not self.matches(current):
                return
            if current['state'] not in CALIBRATION_MOVING:
                result = 'already_idle'
            else:
                self.owner.client.calibration_action(
                    {'action': 'stop', 'session_id': route['session_id']})
                result = 'requested'
            with self.lock:
                self.stats['stop'] = result
        except (ActionError, OSError, KeyError):
            # An uncertain submission must not result in a repeated command.
            return

    def watch(self):
        next_check = monotonic() + 1
        missing_since = None
        while self.owner.guard is self:
            try:
                reason = self.read_events()
            except OSError:
                reason = 'reports_unavailable'
            if reason:
                self.interrupt(reason)
                return
            if monotonic() >= next_check:
                next_check = monotonic() + 1
                try:
                    current = self.owner.client.get_calibration()
                except ActionError:
                    self.interrupt('status_unavailable')
                    return
                if (not self.matches(current) or current.get('state') in
                        CALIBRATION_PARKED | {'cancelled', 'failed'}):
                    return
                # If the log silently stops reporting while upstream charges
                # completed chunks, interrupt rather than trusting a full budget.
                stats = self.status()
                if (current.get('state') == 'feeding' and not current.get('toolhead_sensor')
                        and (current.get('commanded_feed_mm') or 0) > (stats['reported_mm'] or 0)
                        + max(5, stats['events'])):
                    missing_since = missing_since or monotonic()
                    if monotonic() - missing_since >= 1:
                        self.interrupt('travel_unconfirmed')
                        return
                else:
                    missing_since = None
            sleep(.10)


class CalibrationController:
    """Narrow adapter for the official calibration and config APIs."""

    def __init__(self, reader, actions, client=None, motion_log=None):
        self.motion_log = motion_log
        self.guard = None
        self.reader = reader
        self.actions = actions
        self.client = client or MultiACEClient()
        self.binding = None
        self.lock = Lock()

    def _guard_status(self, calibration):
        guard = self.guard
        return guard.status() if guard and guard.matches(calibration) else {}

    def _current(self):
        snapshot = self.reader.read(force=True)
        if snapshot.get('health') != 'live':
            raise ActionError('MultiACE status is not available')
        calibration = self.client.get_calibration()
        if not isinstance(calibration.get('state'), str):
            raise ActionError('MultiACE calibration state is unavailable', 502)
        raw = self.reader.provider_status()
        return snapshot, calibration, as_dict(as_dict(raw).get('ace'))

    def status(self):
        try:
            snapshot, calibration, provider = self._current()
            operation = self.actions.status()
            configured = {}
            # Configuration is read only for display. A config read failure
            # must not hide the active calibration or its stop controls.
            try:
                config = self.client.get_config()
            except ActionError:
                pass
            else:
                for hub in snapshot.get('hubs', []):
                    if hub.get('state') != 'online' or not hub.get('unit'):
                        continue
                    configured[hub['jack']] = [configured_calibration(
                        config, hub['unit']['upstream_index'], slot) for slot in range(4)]
            return {'schema': 1, 'health': 'live', 'calibration': calibration,
                    'hubs': snapshot.get('hubs', []), 'heads': snapshot.get('heads', []),
                    'print_state': snapshot.get('print_state', 'unknown'),
                    'mode': provider.get('mode'), 'manual_park_reset': True,
                    'guard': self._guard_status(calibration), 'configured': configured,
                    'operation': operation}
        except ActionError as exc:
            return {'schema': 1, 'health': 'unavailable', 'error': str(exc),
                    'calibration': None, 'operation': self.actions.status()}

    @staticmethod
    def _route(snapshot, body, *, starting=False):
        jack = body.get('jack')
        unit = _unit(snapshot, jack)
        if unit.get('unit', {}).get('key') != body.get('unit_key'):
            raise ActionError('the unit at this Hub port changed; select the route again')
        slot = _number(body.get('slot'), 'slot', 3)
        head = _number(body.get('head'), 'head', 3)
        item = _unit_slot(unit, slot)
        head_row = next((row for row in snapshot.get('heads', [])
                         if row.get('head') == head), None)
        if head_row is None or head_row.get('ace_driven') is not True:
            raise ActionError('the selected head is not ACE-driven')
        if starting:
            if item.get('state') != 'ready':
                raise ActionError('the selected slot must report filament at its inlet')
            if head_row.get('presence') is not False:
                raise ActionError('the selected head sensor must confirm empty')
            if snapshot.get('print_state') not in IDLE_PRINT_STATES:
                raise ActionError('calibration requires a known, non-printing printer')
        upstream = unit.get('unit', {}).get('upstream_index')
        if type(upstream) is not int or upstream not in range(4):
            raise ActionError('the selected ACE has no stable upstream index')
        scope = body.get('scope', 'ace')
        if scope not in ('ace', 'slot'):
            raise ActionError('scope must be ace or slot', 400)
        return {'jack': jack, 'unit_key': unit['unit']['key'], 'upstream_ace': upstream,
                'slot': slot, 'head': head, 'scope': scope}

    def _validate_binding(self, snapshot, calibration, body):
        if not isinstance(body, dict):
            raise ActionError('request body must be an object', 400)
        binding = self.binding
        session_id = calibration.get('session_id')
        if (binding is not None and binding.get('session_id') is not None
                and binding.get('session_id') != session_id):
            binding = None
        if binding is None:
            ace = calibration.get('ace')
            slot = calibration.get('slot')
            head = calibration.get('head')
            if any(type(value) is not int or value not in range(4)
                   for value in (ace, slot, head)):
                raise ActionError('no active calibration route')
            binding = next(({'jack': hub['jack'], 'unit_key': hub['unit']['key'],
                             'upstream_ace': hub['unit']['upstream_index'],
                             'slot': slot, 'head': head,
                             'scope': calibration.get('scope', 'ace')}
                            for hub in snapshot.get('hubs', [])
                            if hub.get('state') == 'online' and hub.get('unit')
                            and hub['unit'].get('upstream_index') == ace
                            and hub['unit'].get('key')), None)
            if binding is None:
                raise ActionError('calibrated ACE is no longer mapped to a Hub port')
            with self.lock:
                self.binding = {**binding, 'session_id': session_id}
        route = self._route(snapshot, {**binding, **body})
        if any(route[key] != binding[key] for key in ('jack', 'unit_key', 'upstream_ace', 'slot', 'head')):
            raise ActionError('calibration route or ACE identity changed')
        if type(session_id) is not int:
            raise ActionError('MultiACE calibration session is unavailable', 502)
        expected = body.get('session_id')
        if type(expected) is not int or expected != session_id:
            raise ActionError('calibration session changed; reload state')
        if (calibration.get('ace'), calibration.get('slot'), calibration.get('head')) != (
                route['upstream_ace'], route['slot'], route['head']):
            raise ActionError('selected route differs from the active MultiACE calibration')
        if body.get('scope', binding['scope']) not in ('ace', 'slot'):
            raise ActionError('scope must be ace or slot', 400)
        return route

    def start(self, body):
        if not isinstance(body, dict):
            raise ActionError('request body must be an object', 400)
        snapshot = self.reader.read(force=True)
        if snapshot.get('health') != 'live':
            raise ActionError('MultiACE status is not available')
        route = self._route(snapshot, body, starting=True)
        if as_dict(snapshot.get('calibration')).get('state', 'idle') != 'idle':
            raise ActionError('finish or reset the existing calibration before starting')
        mode = as_dict(self.reader.provider_status()).get('ace', {}).get('mode')
        if mode == 'normal':
            raise ActionError('switch MultiACE to multi or head mode first')
        if mode == 'multi' and route['slot'] != route['head']:
            raise ActionError('MultiACE multi mode requires slot and head numbers to match')
        def run(_unused):
            self.client.start_calibration({
                'ace': route['upstream_ace'], 'slot': route['slot'],
                'head': route['head'], 'scope': route['scope']})
            calibration = self.client.get_calibration()
            if (calibration.get('state') != 'prepared'
                    or (calibration.get('ace'), calibration.get('slot'), calibration.get('head')) != (
                        route['upstream_ace'], route['slot'], route['head'])):
                raise ActionError('MultiACE did not prepare the selected route')
            session = calibration.get('session_id')
            if type(session) is not int:
                raise ActionError('MultiACE calibration session is unavailable', 502)
            fresh = self.reader.read(force=True)
            if fresh.get('health') != 'live' or self._route(fresh, body, starting=True) != route:
                raise ActionError('selected route changed before feeding')
            binding = {**route, 'session_id': session}
            caps = _unit(fresh, route['jack'])['unit'].get('caps', {})
            guard = None
            if self.motion_log and caps.get('flash_engine') == 'ace2k' and caps.get('calibration_feed') == 'chunked':
                guard = TravelGuard(self, binding, self.reader.view.ports[route['jack']], self.motion_log)
            with self.lock:
                self.binding = binding
                self.guard = guard
            if guard:
                Thread(target=guard.watch, daemon=True).start()
            self.client.calibration_action({'action': 'feed', 'session_id': session})

        target = {'action': 'calibration_start', **route}
        return self.actions.start_external('ACE_CALIBRATION_START', target, run)

    def _manual_park_reset(self, body, snapshot, calibration, provider, route):
        # A cancelled motion estimate can outlive a physical unload and reinsertion.
        # Only acknowledge an explicit local check. Never infer parking from a gate.
        head = str(route['head'])
        unit = _unit(snapshot, route['jack'])
        current = as_dict(provider.get('calibration'))
        fields = ('state', 'session_id', 'ace', 'slot', 'head')
        if (body.get('manually_parked') is not True
                or calibration.get('state') != 'cancelled'
                or any(current.get(k) != calibration.get(k) for k in fields)
                or calibration.get('toolhead_sensor') is not False
                or current.get('toolhead_sensor') is not False
                or snapshot.get('print_state') not in IDLE_PRINT_STATES
                or not any(row.get('head') == route['head'] and row.get('state') == 'empty'
                           and row.get('presence') is False and row.get('source') is None
                           for row in snapshot.get('heads', []))
                or _unit_slot(unit, route['slot']).get('state') != 'ready'):
            raise ActionError('请确认本次测量已取消、线头已退回且喷头无料')
        devices = [row for row in provider.get('aces', [])
                   if row.get('idx') == route['upstream_ace']
                   and row.get('unit_key') == route['unit_key']]
        if (len(devices) != 1 or devices[0].get('status') != 'ready'
                or devices[0].get('feed_assist') != -1
                or provider.get('status') != 'ready'
                or provider.get('swap_in_progress') is not False
                or provider.get('unload_all_active') is not False
                or provider.get('locate_busy') is not False
                or as_dict(provider.get('tag_op')).get('busy') is not False
                or as_dict(provider.get('calibration_unload')).get('active') is not False
                or any(as_dict(provider.get(k)).get(head) is not False
                       for k in ('head_loading', 'head_feeder'))):
            raise ActionError('请等待料盒操作结束，确认料路后重试')

    def action(self, body):
        if not isinstance(body, dict) or not isinstance(body.get('action'), str):
            raise ActionError('action is required', 400)
        action = body['action']
        if action == 'start':
            return self.start(body)
        if action == 'apply':
            return self.apply(body)
        if action == 'verify_saved':
            return self.verify_saved(body)
        if action not in CALIBRATION_ACTIONS:
            raise ActionError('unsupported calibration action', 400)
        snapshot, calibration, provider = self._current()
        route = self._validate_binding(snapshot, calibration, body)
        state = calibration.get('state')
        manual = action == 'reset' and body.get('manually_parked') is True
        if manual:
            self._manual_park_reset(body, snapshot, calibration, provider, route)
        if (not manual and self._guard_status(calibration).get('halted')
                and action not in ('stop', 'cancel', 'verify_pause')):
            raise ActionError('motion interrupted; check filament position before recovery')
        caps = _unit(snapshot, route['jack'])['unit'].get('caps', {})
        if (self.motion_log and action in ('feed', 'resume') and caps.get('flash_engine') == 'ace2k'
                and caps.get('calibration_feed') == 'chunked' and not self._guard_status(calibration)):
            raise ActionError('cannot resume a measurement without its motion reports')
        if action in ('retract', 'feed_jog'):
            _number(body.get('length'), 'length', 5000)
            if body['length'] < 5:
                raise ActionError('length must be at least 5 mm', 400)
        if action == 'verify_jog' and body.get('length') not in (-10, -5, -2, -1, 1, 2, 5, 10):
            raise ActionError('verify jog must be +/-1, 2, 5 or 10 mm', 400)
        if action == 'verify_hub_jog' and body.get('length') not in (5, 10, 25, 50):
            raise ActionError('hub jog must be 5, 10, 25 or 50 mm', 400)
        if action == 'reset' and not manual and (state in CALIBRATION_MOVING or (
                state not in CALIBRATION_PARKED
                and float(calibration.get('tip_position_mm') or 0) > 0)):
            raise ActionError('return calibration filament to ACE before clearing its session')
        if (action not in ('stop', 'verify_pause', 'cancel', 'reset')
                and snapshot.get('print_state') not in IDLE_PRINT_STATES):
            raise ActionError('calibration requires a known, non-printing printer')
        if action == 'verify_start' and state not in ('complete', 'verified'):
            raise ActionError('measure the route before running verification')
        payload = {'action': action, 'session_id': calibration['session_id']}
        if action in ('retract', 'feed_jog', 'verify_jog', 'verify_hub_jog'):
            payload['length'] = body['length']
        if action == 'verify_start':
            unit = _unit(snapshot, route['jack'])
            values = _calibration_values(calibration, bool(unit['unit'].get('has_decoder')))
            payload.update({'ace': route['upstream_ace'], 'slot': route['slot'],
                            'head': route['head'],
                            'scope': calibration.get('scope', route['scope']),
                            'load_budget': max(values['load_length'], values['retract_length']),
                            'swap': values['swap_retract_length'],
                            'retract': values['retract_length']})

        def run(_unused):
            if manual:
                fresh, latest, ace = self._current()
                checked = self._validate_binding(fresh, latest, body)
                if checked != route:
                    raise ActionError('测量料路已变化，请重新确认')
                self._manual_park_reset(body, fresh, latest, ace, checked)
            self.client.calibration_action(payload)

        return self.actions.start_external('ACE_CALIBRATION_' + action.upper(),
                                           {'action': 'calibration_' + action, **route}, run)

    def verify_saved(self, body):
        snapshot, calibration, _ = self._current()
        route = self._route(snapshot, body, starting=True)
        session = calibration.get('session_id')
        if (type(body.get('session_id')) is not int
                or body['session_id'] != session):
            raise ActionError('calibration session changed; reload state')
        config = self.client.get_config()
        configured = configured_calibration(config, route['upstream_ace'], route['slot'])
        values = configured['values']
        if not configured['calibrated'] or any(key not in values for key in
                ('load_length', 'swap_retract_length', 'retract_length')):
            raise ActionError('this route has no saved MultiACE calibration')
        if not 0 < values['swap_retract_length'] < values['retract_length']:
            raise ActionError('saved splitter and return lengths are inconsistent')

        def run(_unused):
            self.client.calibration_action({
                'action': 'verify_start', 'session_id': session,
                'ace': route['upstream_ace'], 'slot': route['slot'],
                'head': route['head'], 'scope': route['scope'],
                'load_budget': max(values['load_length'], values['retract_length']),
                'swap': values['swap_retract_length'], 'retract': values['retract_length']})
            current = self.client.get_calibration()
            with self.lock:
                self.binding = {**route, 'session_id': current.get('session_id')}

        return self.actions.start_external('ACE_CALIBRATION_VERIFY',
                                           {'action': 'calibration_verify_saved', **route}, run)

    def apply(self, body):
        snapshot, calibration, _ = self._current()
        route = self._validate_binding(snapshot, calibration, body)
        if snapshot.get('print_state') not in IDLE_PRINT_STATES:
            raise ActionError('cannot save calibration during a print or unknown state')
        if self._guard_status(calibration).get('halted'):
            raise ActionError('interrupted measurements cannot be saved')
        if calibration.get('state') not in ('complete', 'verified'):
            raise ActionError('finish calibration before saving route lengths')
        unit = _unit(snapshot, route['jack'])
        values = _calibration_values(calibration, bool(unit['unit'].get('has_decoder')))
        scope = body.get('scope', route['scope'])
        if scope not in ('ace', 'slot'):
            raise ActionError('scope must be ace or slot', 400)

        def run(_unused):
            config = self.client.get_config()
            content, base = config.get('content'), config.get('sha1')
            if not isinstance(content, str) or not isinstance(base, str):
                raise ActionError('MultiACE config response is incomplete', 502)
            updated = patch_calibration_config(content, route['upstream_ace'],
                                               route['slot'], scope, values)
            self.client.update_config({'content': updated, 'base_sha1': base,
                                       'restart_klipper': False})
            confirmed = self.client.get_config()
            if confirmed.get('content') != updated:
                raise ActionError('MultiACE configuration readback differs; reload before saving again')

        target = {'action': 'calibration_apply', **route, 'scope': scope,
                  'values': values, 'restart_required': True}
        return self.actions.start_external('MultiACE /api/config', target, run)


def build_action(snapshot, body):
    if snapshot.get('health') != 'live':
        raise ActionError('MultiACE status is not available')
    if not isinstance(body, dict) or not isinstance(body.get('action'), str):
        raise ActionError('action is required', 400)
    if body['action'] in ('load', 'unload', 'eject', 'dry_start'):
        if snapshot.get('print_state') in ('printing', 'paused'):
            raise ActionError('manual actions unavailable during a print or pause')
        if snapshot.get('print_state') not in IDLE_PRINT_STATES:
            raise ActionError('printer job state is unavailable or unsafe')
    calibration = as_dict(snapshot.get('calibration'))
    if (body['action'] in ('load', 'unload', 'eject', 'dry_start')
            and calibration.get('state', 'idle') not in CALIBRATION_PARKED):
        raise ActionError('finish or cancel the active MultiACE route calibration first')
    action = body['action']
    heads = snapshot.get('heads', [])
    if 'unit_key' in body:
        identity = _unit(snapshot, body.get('jack'))['unit']
        if not body['unit_key'] or identity['key'] != body['unit_key']:
            raise ActionError('the unit at this Hub port changed; select the slot again')

    if action in ('load', 'unload'):
        head = _number(body.get('head'), 'head', 3)
        head_row = next((row for row in heads if row.get('head') == head), None)
        if head_row is None:
            raise ActionError('head %d is not available' % (head + 1))
        if head_row.get('ace_driven') is not True:
            raise ActionError('head %d is not ACE-driven' % (head + 1))
        if action == 'load':
            if head_row.get('state') != 'empty':
                raise ActionError('head %d is not empty' % (head + 1))
            unit = _unit(snapshot, body.get('jack'))
            slot = _number(body.get('slot'), 'slot', 3)
            item = _unit_slot(unit, slot)
            if item.get('state') != 'ready' or item.get('loaded_heads'):
                raise ActionError('the selected slot is not ready to load')
            upstream = unit['unit']['upstream_index']
            return ('ACE_LOAD_HEAD HEAD=%d ACE=%d SLOT=%d' % (head, upstream, slot),
                    {'action': action, 'head': head, 'jack': unit['jack'], 'slot': slot})

        if head_row.get('state') != 'loaded' or not isinstance(head_row.get('source'), dict):
            raise ActionError('head %d has no confirmed ACE source' % (head + 1))
        source = head_row['source']
        if body.get('jack') is not None and body.get('jack') != source.get('jack'):
            raise ActionError('the requested jack is not the head source')
        if body.get('slot') is not None and body.get('slot') != source.get('slot'):
            raise ActionError('the requested slot is not the head source')
        unit = _unit(snapshot, source.get('jack'))
        slot = _number(source.get('slot'), 'slot', 3)
        if slot not in range(4) or not unit.get('unit', {}).get('upstream_index') in range(4):
            raise ActionError('the head source is no longer mapped')
        upstream = unit['unit']['upstream_index']
        return ('ACE_UNLOAD_HEAD HEAD=%d ACE=%d SLOT=%d' % (head, upstream, slot),
                {'action': action, 'head': head, 'jack': unit['jack'], 'slot': slot})

    if action in ('dry_start', 'dry_stop'):
        unit = _unit(snapshot, body.get('jack'))
        if unit['unit'].get('has_dryer') is not True:
            raise ActionError('the selected unit does not report dryer support')
        upstream = unit['unit']['upstream_index']
        if upstream not in range(4):
            raise ActionError('the selected unit has no stable upstream index')
        if action == 'dry_stop':
            return ('ACE_STOP_DRYING ACE=%d' % upstream,
                    {'action': action, 'jack': unit['jack']})
        temp = body.get('temp', 65)
        duration = body.get('duration', 60)
        if type(temp) not in (int, float) or not 1 <= temp <= 65:
            raise ActionError('drying temperature must be between 1 and 65 C', 400)
        if type(duration) is not int or not 1 <= duration <= 1440:
            raise ActionError('drying duration must be between 1 and 1440 minutes', 400)
        return ('ACE_DRY ACE=%d TEMP=%g DURATION=%d' % (upstream, temp, duration),
                {'action': action, 'jack': unit['jack'], 'temp': temp, 'duration': duration})

    if action == 'eject':
        unit = _unit(snapshot, body.get('jack'))
        slot = _number(body.get('slot'), 'slot', 3)
        if unit['unit']['key'] != body.get('unit_key'):
            raise ActionError('the unit at this Hub port changed; select the slot again')
        item = _unit_slot(unit, slot)
        if item.get('state') == 'empty':
            raise ActionError('the selected slot already reports empty; no eject was run')
        if item.get('state') != 'ready':
            raise ActionError('the selected slot inlet state is not confirmed ready')
        if item.get('eject_locked') is True:
            raise ActionError('this slot is locked against eject in MultiACE')
        upstream = unit['unit'].get('upstream_index')
        if type(upstream) is not int or upstream not in range(4):
            raise ActionError('the selected unit has no stable upstream index')
        return ('ACE_EJECT ACE=%d SLOT=%d' % (upstream, slot),
                {'action': action, 'jack': unit['jack'], 'slot': slot,
                 'unit_key': unit['unit']['key'], 'upstream_index': upstream,
                 'heads': item['loaded_heads']})
    raise ActionError('unsupported action', 400)


class ActionController:
    """Serialize supported commands without importing or patching MultiACE."""

    def __init__(self, reader, command):
        self.reader = reader
        self.command = command
        self.lock = Lock()
        self.active = None
        self.last = None
        self.sequence = 0

    def start(self, body):
        with self.lock:
            if self.active is not None:
                raise ActionError('another action is already running')
            script, target = build_action(self.reader.read(force=True), body)
            def dispatch(command):
                if build_action(self.reader.read(force=True), body) != (command, target):
                    raise ActionError('the selected route changed before dispatch')
                self.command(command)

            return self._submit(script, target, dispatch if 'unit_key' in body else None)

    def start_external(self, script, target, runner=None):
        """Submit a narrow official API call through the shared motion queue."""
        with self.lock:
            if self.active is not None:
                raise ActionError('another action is already running')
            return self._submit(script, target, runner)

    def _submit(self, script, target, runner=None):
        self.sequence += 1
        operation = {'id': self.sequence, 'state': 'accepted',
                     'script': script, 'target': target,
                     'started_at': time()}
        accepted = dict(operation)
        self.active = operation
        try:
            Thread(target=self._run, args=(operation, runner), daemon=True).start()
        except RuntimeError:
            self.active = None
            raise
        return {'ok': True, **accepted}

    def _eject_state(self, target):
        snapshot = self.reader.read(force=True)
        try:
            unit = _unit(snapshot, target['jack'])
            slot = _unit_slot(unit, target['slot'])
        except ActionError:
            return 'state_unavailable'
        if (unit['unit']['key'], unit['unit']['upstream_index']) != (
                target['unit_key'], target['upstream_index']):
            return 'unit_changed'
        if slot['state'] == 'ready':
            return 'inlet_occupied'
        if slot['state'] != 'empty':
            return 'state_unavailable'
        if slot['loaded_heads'] or any(
                snapshot['heads'][head]['presence'] is not False for head in target['heads']):
            return 'head_not_clear'
        return 'inlet_empty'

    def _run(self, operation, runner=None):
        target = operation['target']
        try:
            (runner or self.command)(operation['script'])
            if target['action'] == 'eject':
                outcome = self._eject_state(target)
                confirmed = outcome == 'inlet_empty'
                result = {'ok': confirmed, 'outcome': outcome}
                state = 'inlet_empty' if confirmed else 'unconfirmed'
            else:
                result = {'ok': True}
                state = 'submitted'
        except Exception as exc:  # surfaced through status, never swallowed
            result = {'ok': False, 'error': str(exc)}
            state = 'unconfirmed' if target['action'] == 'eject' else 'failed'
        with self.lock:
            operation.update(result, state=state, finished_at=time())
            self.last = dict(operation)
            if self.active is operation:
                self.active = None

    def status(self):
        with self.lock:
            return {'active': dict(self.active) if self.active else None,
                    'last': dict(self.last) if self.last else None}


def server(address, reader, actions=None, web=None, calibration=None):
    # Keep the first-phase test/helper call shape server(address, reader, web)
    # valid while the action controller is optional.
    if web is None and actions is not None and not hasattr(actions, 'start'):
        web, actions = actions, None

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == ENDPOINT:
                snapshot = reader.read()
                if actions is not None:
                    snapshot = {**snapshot, 'operation': actions.status()}
                data = json.dumps(snapshot, allow_nan=False).encode('utf-8')
                mime = 'application/json; charset=utf-8'
            elif self.path == ACTION_STATUS_ENDPOINT and actions is not None:
                data = json.dumps(actions.status(), allow_nan=False).encode('utf-8')
                mime = 'application/json; charset=utf-8'
            elif self.path == CALIBRATION_ENDPOINT and calibration is not None:
                data = json.dumps(calibration.status(), allow_nan=False).encode('utf-8')
                mime = 'application/json; charset=utf-8'
            elif web is not None and self.path in ('/', '/material.mjs', '/calibration.mjs', '/material.css'):
                name, mime = {'/': ('index.html', 'text/html'),
                              '/material.mjs': ('material.mjs', 'text/javascript'),
                              '/calibration.mjs': ('calibration.mjs', 'text/javascript'),
                              '/material.css': ('material.css', 'text/css')}[self.path]
                data = (web / name).read_bytes()
                mime += '; charset=utf-8'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.path == CALIBRATION_ACTION_ENDPOINT and calibration is not None:
                controller = calibration
            elif self.path == ACTION_ENDPOINT and actions is not None:
                controller = actions
            else:
                self.send_error(404)
                return
            try:
                content_type = self.headers.get('Content-Type', '').split(';', 1)[0].strip().lower()
                if content_type != 'application/json':
                    raise ActionError('Content-Type must be application/json', 415)
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0 or length > 16 * 1024:
                    raise ActionError('request body is missing or too large', 400)
                body = json.loads(self.rfile.read(length))
                result = (controller.action(body) if controller is calibration
                          else controller.start(body))
            except ActionError as exc:
                payload = {'ok': False, 'error': str(exc)}
                self.send_response(exc.status)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                payload = {'ok': False, 'error': 'invalid JSON: %s' % exc}
                self.send_response(400)
            except Exception as exc:
                payload = {'ok': False, 'error': str(exc)}
                self.send_response(500)
            else:
                payload = result
                self.send_response(202)
            data = json.dumps(payload, allow_nan=False).encode('utf-8')
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_request(self, *args):
            pass

    return ThreadingHTTPServer(address, Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=Path('/oem/printer_data/config/233-ui/hub.json'))
    parser.add_argument('--port', type=int, default=7138)
    parser.add_argument('--moonraker-port', type=int, default=7125)
    parser.add_argument('--multiace-port', type=int, default=7126)
    parser.add_argument('--local-preview', action='store_true', help='also serve local web assets for offline replay')
    args = parser.parse_args()
    ports = hub_config(json.loads(args.config.read_text()) if args.config.exists() else {})
    reader = Reader(ports, lambda: query_moonraker(args.moonraker_port))
    actions = ActionController(reader, lambda script: post_moonraker_gcode(args.moonraker_port, script))
    calibration = CalibrationController(reader, actions,
                                         MultiACEClient(port=args.multiace_port),
                                         None if args.local_preview else '/oem/klippylogs/klippy.log')
    web = Path(__file__).parent / 'web' if args.local_preview else None
    with server(('127.0.0.1', args.port), reader, actions, web, calibration) as httpd:
        httpd.serve_forever()


if __name__ == '__main__':
    main()
