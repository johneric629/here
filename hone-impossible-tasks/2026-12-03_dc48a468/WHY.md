# dc48a468 — Autoprefixer imageSetFallback option (image-set fallbacks)
Verdict: IMPOSSIBLE (task defect)
Score: 103/106 check lines
Why: Three hidden checks hinge on details the spec never states: where the error "cause" is set for a null target, and whether the CSS fallback pass runs when `add:false`.
Mismatches:
- null-target, numeric-target — UNDERDETERMINED: gold gives TypeError with `cause` = null; we set cause = E_SYNTAX. Spec 4.x rule 4: "`target` must be a string accepted by the resolution grammar; otherwise the E_SYNTAX/E_LIMIT error is translated into the policy TypeError ... original error is kept on error.cause", and the resolver doc says "`undefined`, `null` and numbers are E_SYNTAX". Rule 3 separately says explicit null is a TypeError. Reading it as "type check first, no cause" vs "grammar error with cause" is not decided by the text.
- add-disabled-malformed — HIDDEN/UNDERDETERMINED: gold leaves CSS untouched and does NOT throw with `add:false` + `onError:'throw'` on malformed image-set. We threw. The spec only says validation of the policy happens "even when add:false" and the feature "never changes the meaning of `add`"; it never says the fallback pass is skipped by `add:false`.
