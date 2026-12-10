# d7cb6783 — Pex lockfile mirror policy / plan / session (Python)
Verdict: IMPOSSIBLE (task defect)
Score: 148/151 check lines
Why: Gold contradicts the spec twice. It prints the word "URL" literally in the cycle error message (while hop-limit/unmatched messages fill in the real URL), and it merges two artifacts that land on the same URL with the same hash into one work item, so total is 2 instead of 3.
Mismatches:
- equal-fingerprints — CONTRADICTION: gold total=2; the lock has 3 remote artifacts (alpha primary + 1 additional, beta). Spec 4.2: "A work item is created for every remote file artifact"; "`total` is the number of work items"; 4.5: same URL with same fingerprint "is not a conflict" (nothing about merging). Spec-following answer is 3 (ours).
- identity-before-budget, return-cycle — UNDERDETERMINED (gold inconsistent with siblings): gold message is literally `cycle: rewrite would revisit URL`; we substituted the URL. Spec error table (sec 2) lists `cycle: rewrite would revisit URL` next to `hop-limit: ... exceeded at URL` and `unmatched: ... at URL`, where URL is clearly a placeholder that gold DOES fill in. Only the cycle row is literal in gold.
