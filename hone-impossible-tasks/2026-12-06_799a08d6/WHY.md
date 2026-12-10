# 799a08d6 — Taskflow ResumablePlan selection expressions (C++)
Verdict: IMPOSSIBLE (task defect, narrow)
Score: 55/57 check lines
Why: Gold accepts a space between "!" and the stage name (" ! aLpHa , bEtA "). The spec never says whitespace after the "!" is trimmed, so a literal reading rejects it, which is what we did.
Mismatches:
- spaced-negation — UNDERDETERMINED/HIDDEN: gold = selected 3 stages (all but alpha). We threw "resumable: invalid selector at clause 0". Spec 3.3 step 3: "Each clause is trimmed again; ... A clause is either `*`, `!*` or an optionally negated name `name` / `!name`." Trimming applies to the clause, not to the name after the "!". Gold trims the name again, and also gives `!` alone and `!!alpha` as errors.
- decode-normalization — same root cause (" ! dEcOdE , sToRe ").
Everything else matched (case folding, clause order, trailing/empty clauses, bare "!").
