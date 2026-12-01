# 1902.32 candidate scope

This candidate implements a 65 C maximum and a confirmed touchscreen bay swap.
It does **not** implement empty-slot spool rotation. Do not expose an enabled
rotation switch until the connected ACE firmware advertises an implementation.

ACE2K 0.17.0 does not implement the Anycubic V2 drying `auto_roll` field. Its
feed and rollback distances close on the filament encoder. An empty inlet has
no filament moving the encoder; using a rollback as a timed motor command
would therefore be interpreted as a stalled filament and may prevent normal
automatic insertion. The motor FG counter is independent, but a production
rotation command also needs bounded movement, fresh empty-inlet sensing,
preemption for an insertion or another lane operation, motor-stall and link
loss protection, and an explicit result. It must coexist with RFID motion and
heater controls. The user's specially scaled encoder MCU and standard ACE2K
images both require separate verification. Do not change or disable the
existing feed and heater protections to emulate this function.

The two supported changes still require an actual screen/device acceptance
test. `ACE_UNLOAD_HEAD` returns the original source to the ACE; it is not an
`ACE_SLOT_EXIT`.
