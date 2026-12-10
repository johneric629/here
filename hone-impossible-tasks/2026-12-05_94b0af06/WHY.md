# 94b0af06 — Seneca checkpoint-outbox plugin (JS)
Verdict: MIXED
Score: 62/69 check lines
Why: Six failures share one cause: the spec example does `await seneca.ready()` then `seneca.export('checkpoint-outbox/create')`, but in this Seneca `ready()` returns the instance (not a promise), so `await` does not wait and our export is still missing (probe gets "create is not a function"). Gold makes it work some way the spec does not describe. One further line is an unstated detail.
Mismatches:
- installed-controller-binding, inclusive-controller-pruning, synchronous-fence-and-busy, handler-mutations-and-reselection, sleeping-group-and-limit, controller-drain-validation — OUR BUG (hard, only half-hinted): spec 1 "Install it once on a root instance, wait for `ready`, and take the `create` export" with `await seneca.ready()`. Fix would be exporting synchronously / making ready awaitable. With a callback-style ready wait, our code passes all of these.
- retry-checkpoint-freshness — UNDERDETERMINED: after a failed attempt with retries left, gold clears `startedAt` to null; we kept the old time. Spec 7 (fail path, ~l.415) says only "returns to pending with error set, finishedAt reset to null, availableAt = ..."; startedAt is not mentioned (only restore recovery, ~l.549, says startedAt cleared).
