"""Session-scoped ownership of confirmed physical routes.

All motion callers must acquire the SAME owner before sending anything.
A read/check alone is not a lease. The route must come from verified physical
topology, never HEAD == SLOT. No device I/O or firmware packaging in this file.
"""
import fcntl
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Route:
    uid: str
    port: str
    lane: int
    reader: str
    heads: tuple

    def __post_init__(self):
        if (not isinstance(self.uid, str) or not self.uid
                or not isinstance(self.port, str) or not self.port
                or type(self.lane) is not int or not 0 <= self.lane < 4
                or not isinstance(self.reader, str)
                or not isinstance(self.heads, tuple)
                or any(type(h) is not int or not 0 <= h < 4 for h in self.heads)
                or len(set(self.heads)) != len(self.heads)):
            raise ValueError("invalid explicit physical route")

    def conflicts(self, other):
        # A replaced unit on the same port must not evade a recovery hold.
        same_identity = self.uid == other.uid or self.port == other.port
        moved_identity = self.uid != other.uid or self.port != other.port
        return (same_identity and
                    (self.lane == other.lane or bool(self.reader) and self.reader == other.reader
                     or moved_identity and bool(self.reader and other.reader))
                or bool(set(self.heads) & set(other.heads)))


@dataclass(frozen=True)
class Claim:
    token: str
    route: Route
    state: str


class RouteBusy(RuntimeError):
    pass


class RouteOwner:
    """Serialize access between providers without restoring old task errors."""
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._mutex = threading.RLock()
        self._broken = False
        self._claims = {}
        self._lock = open(str(self.path) + ".lock", "a+b")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self._lock.close()
            raise

    def close(self):
        with self._mutex:
            self._broken = True
            self._lock.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _require_usable(self):
        if self._broken:
            raise RuntimeError("route owner unavailable")

    def _change(self, claims):
        self._require_usable()
        self._claims = claims

    def reserve(self, route):
        if not isinstance(route, Route):
            raise TypeError("explicit Route required")
        with self._mutex:
            self._require_usable()
            if any(route.conflicts(c.route) for c in self._claims.values()):
                raise RouteBusy("physical route already held")
            token = uuid.uuid4().hex
            claim = Claim(token, route, "reserved")
            self._change({**self._claims, token: claim})
            return claim

    def snapshot(self):
        with self._mutex:
            self._require_usable()
            return tuple(self._claims.values())

    def _get(self, claim):
        self._require_usable()
        current = self._claims.get(claim.token)
        if current != claim:
            raise RouteBusy("stale route claim")
        return current

    def mark_dispatched(self, claim):
        """Commit before the first possible wire write. Never replay this call."""
        with self._mutex:
            current = self._get(claim)
            if current.state != "reserved":
                raise RouteBusy("already dispatched or recovering")
            updated = Claim(current.token, current.route, "dispatched")
            self._change({**self._claims, updated.token: updated})
            return updated

    def mark_verified(self, claim):
        """Mark verified completion while keeping the motion reservation."""
        with self._mutex:
            current = self._get(claim)
            if current.state not in ("dispatched", "recovery"):
                raise RouteBusy("no dispatched operation to complete")
            updated = Claim(current.token, current.route, "verified")
            self._change({**self._claims, updated.token: updated})
            return updated

    def hold_recovery(self, claim):
        with self._mutex:
            current = self._get(claim)
            updated = Claim(current.token, current.route, "recovery")
            self._change({**self._claims, updated.token: updated})
            return updated

    def abandon_before_dispatch(self, claim):
        with self._mutex:
            current = self._get(claim)
            if current.state != "reserved":
                raise RouteBusy("motion may have started")
            self._change({k: v for k, v in self._claims.items() if k != current.token})

    def abandon_refused_start(self, claim):
        """The exact worker task confirmed that its START did not move."""
        with self._mutex:
            current = self._get(claim)
            if current.state != "dispatched":
                raise RouteBusy("no refused start to settle")
            self._change({k: v for k, v in self._claims.items() if k != current.token})

    def release_verified(self, claim, verify):
        """Coordinator-only: verifier must prove this claim's live stop AND route.

        The verifier must be nonblocking, not yield, and not start motion.
        It must use the actual connection/task evidence. No timeout releases.
        Caller must serialize verification with its transport and motion paths.
        """
        with self._mutex:
            current = self._get(claim)
            if current.state == "reserved" or verify(current) is not True:
                raise RouteBusy("no verified stop and route")
            self._change({k: v for k, v in self._claims.items() if k != current.token})
