# fb63d847 — Offline export-matrix auditing for TypeScript SDK releases (Python)
Verdict: IMPOSSIBLE (task defect)
Score: 67/79 check lines
Why: The spec contradicts itself on exit codes and never says which JSON pointer to report for several errors, so the hidden answer picks one reading a solver could not know. Hone's own API showed 0 of 128 miners passed. (From the earlier hand diagnosis in run/diag/r37_result.md, which the reproduction here matched line for line.)
Mismatches:
- constructor JSON-incompatible inputs (4 lines) — UNDERDETERMINED: gold reports pointer "" (root); spec only says "pointer into the value being validated", never root.
- from_json bad schema version (3 lines) — UNDERDETERMINED: gold root ""; spec says "root pointer for shape problems, the offending field's pointer for value problems" without saying which one a wrong version is.
- from_json "profiles": null (1 line) — CONTRADICTION: gold rejects it, but the spec says from_json "runs the identical checks" as the constructor, and the constructor accepts profiles=None.
- CLI missing / non-file / escaping targets (4 lines) — CONTRADICTION: gold exits 1; spec run() step 3 says these raise ENTRY, and ENTRY (an AuditError) means exit 2.
