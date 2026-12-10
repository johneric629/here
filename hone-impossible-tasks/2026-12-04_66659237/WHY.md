# 66659237 — Pygments "tokenjournal" formatter and recovery reader
Verdict: VERY HARD (our bug, but borderline underdetermined)
Score: 159/161 check lines
Why: A journal frame whose two neighbouring rows have the same token name (not merged) must be rejected as a "format" error, in both strict and recover modes. The spec requires merging but its list of read-time checks never names this case, so we accepted the frame as valid.
Mismatches:
- malformed-unmerged-rows-strict and -recover (one root cause) — OUR BUG, weakly UNDERDETERMINED: gold = JournalError code "format". Spec 4.3: "adjacent emitted fragments with equal canonical token names are merged into one row", and the error table lists `format` for "violated normalization invariants". A solver who ties those two together gets it. But the read steps in section 7 (item 4) list only three invariants (no CR in lf mode, pending null in preserve mode, final-frame contents) and do not list merging. We accepted the frame, which then ran to a missing final frame (strict: "truncated"; recover: returned a partial result).
- Note: the probe's other bad-frame cases deliberately alternate token names, which shows the authors treat unmerged rows as invalid.
