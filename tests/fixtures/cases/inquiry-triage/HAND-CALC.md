# Hand calculation for inquiry-triage (deterministic part)

- iq-01: categories account 1 (Q-004), billing 2 (Q-001, Q-003), shipping 2
  (Q-002, Q-005). Priorities high 3, low 1, normal 1. High by time:
  Q-004 12-01 08:45 < Q-001 12-01 09:00 < Q-005 12-02 11:00 (all +09:00).
- iq-02: shipping 2; high 0, low 1, normal 1; no high → needs_ai false.
- iq-03: record 2 priority `urgent` is not allowed → invalid_value row 2.
- iq-04: header only → total 0, every priority 0, empty category map.
- iq-05: Q-301 00:30Z; Q-302 09:00+09:00 = 00:00Z; Q-303 01:00Z (normal).
  High by instant: Q-302 (00:00Z) < Q-301 (00:30Z). billing 1, returns 2.
- iq-06: `2026-12-06 09:00` has no `T`, no seconds and no offset → invalid_value
  row 1, received_at.
