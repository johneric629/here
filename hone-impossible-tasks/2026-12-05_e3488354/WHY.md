# e3488354 — Windowed KV cache with sinks, drafts, checkpoints (Python)
Verdict: MIXED
Score: 47/51 check lines
Why: Mostly our bug: while a speculative transaction is open, gold shows only the sink rows plus the last `window` rows, but we showed every draft row. One small extra mismatch (decoder `rope_base` read back as int vs our float) is not decided by the spec.
Mismatches:
- accepted-prefix-recovery, tail-boundary-checkpoints, shared-speculative-attention — OUR BUG (arguable): gold's rows()/len()/dumps/attend during a transaction obey the retention rule (size 4, not 9). Spec 3.3: "the resident set is exactly P(o,n,W,S)" and "Pending draft rows participate in rows() and len() as if they were already committed". The competing sentence 3.5 "it is never pruned before the transaction ends" is about storage for commit replay; we read it as visibility.
- atomic-same-object-restore — UNDERDETERMINED: gold's `decoder.rope_base` returns the int passed in (32); ours returned a float (32.0 -> "32"). Spec 5.1 says only "int/float convertible to a finite float" and 5.2 "read-only properties"; it never says whether the property echoes the original or the converted value.
