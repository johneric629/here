# 67a2ae64 — Go coverage "window" endpoint (POST /v1/cover/window)
Verdict: IMPOSSIBLE (task defect)
Score: 123/126 check lines
Why: Gold trims the double slash when a worker address ends in "/", although the spec says nothing is trimmed and shows plain concatenation. An empty registered service name is also unspecified.
Mismatches:
- exact-address-identities, slash-selected — CONTRADICTION: gold's worker receives `/v1/cover/profile` for address `http://host/`. Spec (docs/coverage-windows.md): "POST <address>/v1/cover/profile", "An address registered with a terminal slash ... [is a] different worker", "Nothing is trimmed, folded or normalized anywhere in the window". Literal concatenation (what the legacy client does, `"%s%s"`) gives `//v1/cover/profile`, which is what we sent.
- empty-service — UNDERDETERMINED: service `empty` is registered with zero addresses. Gold: 422 `no_profiles`. We: 404 `selection`. Spec: "An unknown selector is a selection error" and "if the selection is empty ... no_profiles". It never says whether a name registered with no addresses counts as known. (Reasonable reading favours gold, but the spec doesn't say.)
