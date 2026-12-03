"""Host-side native exit controller on Klipper's reactor, using its writer queue.

Only independently verified parked tips may enter begin_parked(). The trusted
route verifier must issue ParkedProof from real physical parking evidence and
fresh counters; UI-supplied flags, inlet present, and empty head alone do not
prove it. There is deliberately no public endpoint in this staging step.
"""
from dataclasses import dataclass
from math import isfinite
import logging
from .cloud_route_owner import Route, RouteOwner
from .native_eject_contract import CLEARABLE_EXIT_FAULTS, Operation, outcome
from .ace_protocol import LaneSample

MOTION = frozenset(('feed_filament','unwind_filament','start_feed_assist',
                    'update_feeding_speed','update_unwinding_speed',
                    'tag_read_motion','tag_read_load','relax_buffer'))


@dataclass(frozen=True)
class ExitProof:
    ace: int
    slot: int
    uid: str
    port: str
    transport: object
    encoder: int
    motor: int
    observed_at: float


@dataclass(frozen=True)
class ParkedProof(ExitProof):
    """A parked lane confirmed by the operator and stationary counters."""


@dataclass(frozen=True)
class ReleasedHeadProof(ExitProof):
    """A verified hot release whose strand still owns the common tube."""


@dataclass
class HostJob:
    claim: object
    proof: ExitProof
    speed: int
    state: str = 'preparing'
    identity: dict = None
    pending: int = 0
    deadline: float = 0.
    prepare_deadline: float = 0.
    issued_at: float = 0.
    reason: str = ''
    terminal_state: str = 'complete'
    check_when_empty: bool = False
    receipt_request: tuple = None
    receipt_retried: bool = False


class HostNativeExit:
    def __init__(self, ace, path):
        self.ace=ace
        self.owner=RouteOwner(path)
        self.jobs={}
        self.serial=0
        self.timer=None

    def now(self):
        return self.ace.reactor.monotonic()

    def install_timer(self):
        if self.timer is None:
            self.timer=self.ace.reactor.register_timer(self.tick,self.now()+.1)

    def close(self):
        if self.timer is not None:
            self.ace.reactor.unregister_timer(self.timer)
            self.timer=None
        self.owner.close()

    def _same(self,p):
        a=self.ace
        return (a._connected_per_ace.get(p.ace) and a._serials.get(p.ace) is p.transport
                and p.ace < len(a._ace_devices) and str(a._ace_devices[p.ace]) == p.port
                and a._unit_key(p.ace)==p.uid
                and getattr(a._protocols.get(p.ace),'NAME','')=='ace2k')

    def _exit_route(self,p):
        a=self.ace
        if not self._same(p) or a._ace_mode!='multi' or not a.head_uses_ace(p.slot):
            return False
        ps=a.printer.lookup_object('print_stats',None)
        if ps is None or getattr(ps,'state','') not in ('standby','complete','cancelled','error'):
            return False
        if a._get_heads_for_ace_slot(p.ace,p.slot) or p.slot in a._bg_lanes_on(p.ace):
            return False
        if isinstance(p, ReleasedHeadProof):
            if (a._bg_staged.get(p.slot) != (p.ace,p.slot)
                    or a._bg_staged_uid.get(p.slot) != p.uid
                    or not a._staged_route_identity_valid(p.slot,p.ace,p.slot)
                    or any(h != p.slot and route == (p.ace, p.slot) for h, route in a._bg_staged.items())
                    or a._head_source.get(p.slot) is not None
                    or a._head_sensor_present(p.slot) is not False):
                return False
        elif any(tuple(s)==(p.ace,p.slot) for s in a._bg_staged.values() if s):
            return False
        if p.slot in a._loading_heads:
            return False
        c=a._calibration_route_occupied()
        return not c or (c.get('ace'),c.get('slot'))!=(p.ace,p.slot)

    def begin_parked(self,p,speed):
        if type(p) is not ParkedProof:
            raise ValueError('live verified parked route required')
        return self._begin(p,speed)

    def begin_released(self,p,speed):
        if type(p) is not ReleasedHeadProof:
            raise ValueError('verified hot release required')
        return self._begin(p,speed)

    def _begin(self,p,speed):
        # This is an internal call, not a web API that may assert parking.
        if (type(p.ace) is not int or not 0<=p.ace<4
                or type(p.slot) is not int or not 0<=p.slot<4 or not p.uid.startswith('uid:')
                or type(p.encoder) is not int or type(p.motor) is not int
                or not -(2**31)<=p.encoder<2**31 or not 0<=p.motor<2**32
                or not isfinite(p.observed_at) or not 0<=self.now()-p.observed_at<=3.5
                or type(speed) is not int or not 9000<=speed<=80000 or not self._exit_route(p)):
            raise ValueError('Exit route or lane telemetry changed')
        claim=self.owner.reserve(Route(p.uid,p.port,p.slot,'',()))
        j=HostJob(claim,p,speed,prepare_deadline=self.now()+15,issued_at=self.now())
        self.jobs[claim.token]=j
        params = dict(token=claim.token, uid=p.uid, index=p.slot, park_anchor=[p.encoder,p.motor])
        if isinstance(p, ReleasedHeadProof):
            params['released_head'] = p.slot
        self._send(j,'prepare',params)
        return claim.token

    def _matches(self, j, data):
        return (isinstance(data,dict) and all(data.get(k)==v for k,v in
                dict(token=j.claim.token,uid=j.proof.uid,index=j.proof.slot).items())
                and type(data.get('seq')) is int and 1<=data['seq']<=255
                and isinstance(data.get('epoch'),str) and bool(data['epoch'])
                and (j.identity is None or all(data.get(k)==v for k,v in j.identity.items())))

    def _send(self,j,verb,params=None,*,receipt_retry=False):
        if not self._same(j.proof):
            self._recover(j,'connection changed',stop=False)
            return
        self.serial+=1
        number=self.serial
        j.pending=number
        j.deadline=self.now()+5
        request={'method':'native_exit_'+verb,'params':dict(params if params is not None else j.identity)}
        j.receipt_request = (verb, request['params']) if verb in ('release', 'abort') else None
        j.receipt_retried = receipt_retry
        controller=self
        def reply(self,response):
            if j.pending!=number:
                return  # stale callback must not complete a newer request
            j.pending=0
            try:
                controller._reply(j,verb,response)
            except Exception as exc:
                controller._recover(j,str(exc))
        try:
            self.ace.send_request_to(j.proof.ace,request,reply)
        except Exception as exc:
            self._recover(j,str(exc))

    def _recover(self,j,reason,stop=True,check_when_empty=False):
        j.pending=0
        j.state='recovery'
        j.reason=str(reason)[:200]
        j.check_when_empty = check_when_empty
        if j.claim.state!='recovery':
            j.claim=self.owner.hold_recovery(j.claim)
            sent = getattr(self.ace, '_lane_report_sent', None)
            if sent is not None:
                sent.pop(j.proof.ace, None)
        if stop and not j.receipt_request and j.identity and self._same(j.proof):
            # A close request only follows a refusal before motion or verified standstill.
            self.ace.send_request_to(j.proof.ace,{'method':'native_exit_stop',
                                    'params':dict(j.identity)},None)

    def _terminal_verdict(self,j,d):
        e=d.get('evidence')
        if not isinstance(e,dict):
            return None
        try:
            a,b=(LaneSample(**e[name]) for name in ('first','second'))
            op=Operation(j.proof.uid,j.identity['epoch'],j.proof.slot,j.identity['seq'],j.issued_at)
            verdict = outcome(op,e['event'],a,b,event_received_at=e['event_at'],now=self.now(),
                              device_uid=j.proof.uid,connection_epoch=j.identity['epoch'],
                              fault_event=e.get('fault_event'))
            return verdict if verdict == e.get('verdict') else None
        except (KeyError,TypeError,ValueError):
            return None

    def _reply(self,j,verb,response):
        if not self._same(j.proof):
            self._recover(j,'connection changed',stop=False)
            return
        if isinstance(response,dict) and response.get('code') not in (None,0):
            detail = str(response.get('msg') or 'request refused')[:150]
            if verb == 'prepare' and j.claim.state == 'reserved':
                # PREPARE has no wire START. A definite refusal leaves any
                # released strand under its existing staged owner.
                self.owner.abandon_before_dispatch(j.claim)
                j.state, j.reason = 'cancelled', 'Native prepare refused: '+detail
            else:
                self._recover(j, 'Native '+verb+' refused: '+detail)
            return
        if (not isinstance(response,dict) or response.get('code')!=0
                or not self._matches(j,response.get('result'))):
            self._recover(j,'native reply unconfirmed')
            return
        d=response['result']; state=d.get('state')
        if j.identity is None:
            if verb!='prepare' or state!='preparing':
                self._recover(j,'prepare not confirmed'); return
            j.identity={k:d[k] for k in ('token','uid','epoch','index','seq')}
            return
        if verb == 'abort' and state == 'aborted':
            if j.claim.state == 'reserved':
                self.owner.abandon_before_dispatch(j.claim)
                j.state = 'failed' if j.reason else 'cancelled'
            else:
                self.owner.abandon_refused_start(j.claim)
                j.state, j.reason = 'failed', 'ACE 未启动退出，可重新试一次。'
            return
        if verb=='release' and state=='released' and j.claim.state=='verified':
            self.owner.release_verified(j.claim,lambda c:c.state=='verified')
            sent = getattr(self.ace, '_lane_report_sent', None)
            if sent is not None:
                sent.pop(j.proof.ace, None)
            j.state = j.terminal_state
            if j.state == 'failed':
                j.reason = '退出未完成。入口已确认无料且电机停稳，恢复锁已解除。'
                logging.warning('[multiACE] Native exit fault cleared, inlet empty and stopped uid=%s slot=%d seq=%d',
                                j.proof.uid, j.proof.slot, j.identity['seq'])
            elif j.state == 'cancelled':
                j.reason = '退出已停止。'
            return
        if state=='ready' and j.claim.state=='reserved':
            if not self._exit_route(j.proof):
                self._send(j,'abort'); return
            j.claim=self.owner.mark_dispatched(j.claim)
            j.issued_at=self.now()
            j.state='starting'
            self._send(j,'start',dict(j.identity,speed_um_s=j.speed)); return
        if state == 'not_started' and j.claim.state in ('reserved', 'dispatched'):
            j.reason = 'ACE 未启动退出，可重新试一次。'
            self._send(j, 'abort')
            return
        if state == 'verified' and j.claim.state in ('dispatched', 'recovery'):
            verdict = self._terminal_verdict(j,d)
            if (verdict not in ('complete', 'cleared', 'cancelled')
                    or (j.claim.state == 'recovery' and verdict != 'cleared')
                    or not isinstance(d.get('proof'), str) or not d['proof']):
                self._recover(j,'invalid terminal evidence'); return
            evidence = d['evidence']
            if verdict == 'cleared':
                if not self._exit_route(j.proof):
                    self._recover(j, 'Eject route changed before clearance', stop=False, check_when_empty=True)
                    return
                j.terminal_state = 'failed'
            elif verdict == 'cancelled':
                j.terminal_state = 'cancelled'
            logging.info('[multiACE] Native exit verified uid=%s slot=%d seq=%d event=%s first=%s second=%s',
                         j.proof.uid, j.proof.slot, j.identity['seq'], evidence['event'],
                         evidence['first'], evidence['second'])
            j.claim=self.owner.mark_verified(j.claim)
            j.state='releasing'
            self._send(j,'release',dict(j.identity,proof=d['proof'])); return
        if state in ('preparing','running','stopping','verifying') and not (
                state=='preparing' and j.claim.state!='reserved'):
            if j.claim.state != 'recovery':
                j.state=state
            return
        detail = d.get('reason') or (d.get('event') or {}).get('kind')
        reason = 'native exit '+str(state)
        self._recover(j,reason if detail is None else reason+' ('+str(detail)+')',
                      stop=state not in ('stopped','recovery'),
                      check_when_empty=state == 'recovery' and (
                          detail in CLEARABLE_EXIT_FAULTS
                          or verb == 'release' and j.terminal_state == 'failed'))

    def tick(self,eventtime):
        for j in tuple(self.jobs.values()):
            if j.state in ('complete','failed','cancelled'): continue
            if j.state == 'recovery':
                if not j.check_when_empty or not self._same(j.proof):
                    continue
                if not j.pending:
                    slots = self.ace._info_per_ace.get(j.proof.ace, {}).get('slots') or ()
                    if (j.proof.slot >= len(slots)
                            or slots[j.proof.slot].get('status') != 'empty'
                            or slots[j.proof.slot].get('lane_mode') != 'idle'
                            or not self._exit_route(j.proof)):
                        continue
            if not self._same(j.proof):
                self._recover(j,'connection changed',stop=False)
            elif j.pending and eventtime>=j.deadline:
                if j.receipt_request and not j.receipt_retried:
                    # Only ABORT and RELEASE can be replayed for their exact receipt.
                    self._send(j, *j.receipt_request, receipt_retry=True)
                else:
                    self._recover(j,'native response timeout')
            elif not j.pending:
                if j.claim.state=='reserved' and eventtime>=j.prepare_deadline:
                    if j.identity: self._send(j,'abort')
                    else: self._recover(j,'prepare timed out')
                elif j.identity:
                    self._send(j,'status')
        return eventtime+.25

    def cancel(self,token):
        j=self.jobs.get(token)
        if j is None or j.state in ('complete','failed','cancelled','releasing','recovery'):
            return False
        if j.pending and j.receipt_request:
            return False
        if j.identity is None:
            self._recover(j,'prepare cancelled')
            return True
        j.state='stopping'
        self._send(j,'abort' if j.claim.state=='reserved' else 'stop')
        return True

    def mask(self,idx,recovery_only=False):
        if not 0<=idx<len(self.ace._ace_devices): return 0
        uid=self.ace._unit_key(idx); port=str(self.ace._ace_devices[idx])
        out=0
        for c in self.owner.snapshot():
            if c.route.uid!=uid and c.route.port!=port: continue
            j=self.jobs.get(c.token)
            if recovery_only and j is not None and j.state!='recovery' and self._same(j.proof):
                continue
            out|=1<<c.route.lane
        return out

    def blocks(self,idx,request):
        if request.get('method') not in MOTION:
            return False
        mask=self.mask(idx)
        if not mask: return False
        p=request.get('params') or {}
        lane=p.get('index',p.get('slot'))
        return bool(mask & (1<<lane)) if type(lane) is int and 0<=lane<4 else True

    def status(self):
        out=[dict(token=j.claim.token,ace=j.proof.ace,slot=j.proof.slot,
                  state=j.state,reason=j.reason) for j in self.jobs.values()]
        for c in self.owner.snapshot():
            if c.token not in self.jobs:
                out.append(dict(token=c.token,uid=c.route.uid,slot=c.route.lane,state='recovery'))
        return out
