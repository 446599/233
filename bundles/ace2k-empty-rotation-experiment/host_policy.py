"""Experimental empty-slot eligibility; not wired to the running provider.

The caller must build occupancy from the real head sources, staged strands,
recovery claims, active lane operations and unknown source paths. An empty
entrance sensor alone is not proof that the rest of the path is clear.
"""

SLOT_COUNT = 4


def eligible_slots(*, connected, drying, supported, gate_fresh, gates,
                   ownership_mask, uncertain_mask, motion_mask):
    """Return only slots proven eligible from one coherent telemetry snapshot.

    Masks use the physical ACE's local zero-based slot numbering. A missing or
    invalid mask means the caller cannot establish safety for this snapshot.
    """
    if not (connected and drying and supported and gate_fresh):
        return ()
    if not isinstance(gates, (list, tuple)) or len(gates) != SLOT_COUNT:
        return ()
    masks = (ownership_mask, uncertain_mask, motion_mask)
    if any(type(mask) is not int or mask < 0 or mask > 0x0F for mask in masks):
        return ()
    excluded = ownership_mask | uncertain_mask | motion_mask
    return tuple(i for i, gate in enumerate(gates)
                 if type(gate) is int and gate == 0 and not (excluded & (1 << i)))
