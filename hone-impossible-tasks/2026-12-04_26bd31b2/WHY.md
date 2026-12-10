# 26bd31b2 — IRC watch-list journal (WATCHLOG, ReadWatch)
Verdict: IMPOSSIBLE (task defect)
Score: 119/120 check lines
Why: One read-history case expects a "FUTURE" error that the spec's own rule does not produce. The spec says FUTURE happens only when the start cursor is past the newest event, but the probe's start cursor is fine and only the end cursor is past it.
Mismatches:
- future-endpoint-before-gap — CONTRADICTION: the probe reads after=0, through=66 when Head=65 and Floor=1. Gold returns FUTURE. Spec section 8 says: "2. `ErrWatchFuture` when `after > Head`; 3. `ErrWatchGap` when `after < Floor`". Here after=0 is not > 65, and it is < Floor, so the spec yields GAP, which is what we printed. Gold instead treats through > Head as FUTURE and checks it before GAP. The error table ("A read cursor that lies beyond the newest event") is vague enough to read as covering `through`, but section 8 gives the exact test and it says `after`.
- Nothing else differs. (Our output matches the spec literally.)
