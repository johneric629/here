# adf76b59 — Reachy Mini SDK pose journal / capturePoseJournal (TypeScript)
Verdict: IMPOSSIBLE (task defect)
Score: 37/41 check lines
Why: All four failures are one unstated rule: gold marks the very first frame captured by a new capture as `reset: true`; we only set reset after a lifecycle event, as the spec says. Nothing in the spec tells you a new capture starts with a pending reset.
Mismatches:
- capture-listeners-before-subscribe, capture-partials-and-ignored-detail, capture-lifecycle-collapse, capture-failure-recovery — HIDDEN: first frame has reset:true in gold, false in ours. Spec (capture section): lifecycle events "set a pending reset ... The next captured state is then appended with `reset: true`"; the `journal.append` default is `reset: false`. No text says capture begins with a pending reset (or that the first frame of an empty journal is a reset). Plausible design, but unspecified, so a careful solver has no way to know.
