"""Experimental empty-inlet rotation eligibility; not wired to the provider."""

SLOT_COUNT = 4


def eligible_slots(*, connected, drying, supported, gate_fresh, gates,
                   motion_mask):
    """Return slots whose inlet is empty and motor is not already in use.

    The motion mask uses the physical ACE's local zero-based slot numbering.
    """
    if not (connected and drying and supported and gate_fresh):
        return ()
    if not isinstance(gates, (list, tuple)) or len(gates) != SLOT_COUNT:
        return ()
    if type(motion_mask) is not int or not 0 <= motion_mask <= 0x0F:
        return ()
    return tuple(i for i, gate in enumerate(gates)
                 if type(gate) is int and gate == 0 and not (motion_mask & (1 << i)))
