# eb4ca3be — Versioned message streams for Horizon (JS)
Verdict: IMPOSSIBLE (task defect)
Score: 38/39 check lines (one line differs)
Why: The spec shows the exact legacy wiring code, and the gold output does not follow it. Following the spec text word for word fails the one hidden check.
Mismatches:
- legacy-valid-response — CONTRADICTION: gold shows `horizon.alert("info","plain")` called with 2 arguments. The spec's wiring snippet (doc/source/topics/message-streams.md, section 9.3) says `horizon.alert(item[0], item[1], item[2]);`, so a 2-element legacy tuple gives a 3rd argument of `undefined`, which the probe records as `null`. The existing horizon.messages.js line 72 does the same. Gold must forward only the arguments present (apply/spread), which no text says. Spec also says "Nothing else in the alert machinery changes" (9.3).
