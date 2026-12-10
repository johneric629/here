# c20c1569 — Pipeline checkpoints (Python, execute_checkpointed + CheckpointStore)
Verdict: IMPOSSIBLE (task defect)
Score: 85/89 check lines
Why: Two unstated behaviours decide the failures. Gold writes only ONE checkpoint for an empty pipeline run with max_steps=0 (we also wrote a "completed" one, so every revision is +1). Gold also hands each retry attempt a fresh copy of the step input; the spec never says so.
Mismatches:
- store-detached-roundtrip, store-unicode-identities, store-stale-write (3 lines, same cause) — UNDERDETERMINED: gold's prepare() on a zero-step pipeline with max_steps=0 leaves revision 1; we got 2. Spec 7.6 only says a write happens "after each step completes" and 5.2 "Each successful write assigns the next revision"; 7.4 says "0 means prepare the run but execute nothing"; nothing says whether an empty pipeline gets a final "completed" write. 7.6 read literally supports gold (no step, no write), so a careful solver might get it, but "never blocked ... final transition to completed" (7.2) points the other way.
- retry-input-isolation — UNDERDETERMINED/HIDDEN: gold gives every retry attempt its own deep copy of the step input (calls [0,0]); we reused one mutated copy (calls [0,1]). Section 7.7 "Isolated retries" only defines per-step retry budgets; it never mentions copying input per attempt.
