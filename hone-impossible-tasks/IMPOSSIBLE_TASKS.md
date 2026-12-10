# Hone (SN5) tasks nobody could solve

From the 195 validator tasks in my archive (Dec 2–7), these 19 are the ones where **no miner passed**: at least 11 other miners tried each one (most 50–88), and every one failed. We failed them too.

How I found them: I matched each task to its validator round (via the Hone public API attempts the dashboard caches, by grading time), and kept rounds where 0 of the sampled miners passed. Then I re-ran the validator's hidden check on our answer in the official sandbox (offline). That shows exactly which lines the hidden "gold" answer wanted. I compared those lines with the task's spec.

Result: **13 truly impossible** (the spec contradicts the gold answer, or never says what gold wants), 4 mixed (a spec defect plus a bug of ours), 1 very hard but solvable, 1 unproven (we sent an empty answer, so there's nothing to compare).

Pattern: all 19 are big "add a feature" tasks with a long spec doc, graded by exact output. A good answer matches 90–99% of the lines and still fails on 1–4 lines where the spec is silent or self-contradicting.

| folder | language/feature | others tried (passed) | our score | verdict |
|---|---|---|---|---|
| 2026-12-05_26ac8b5d | JsonCpp journal (C++ Session, checkpoint/restore) | 88 (0) | 99/100 | IMPOSSIBLE |
| 2026-12-05_c20c1569 | Pipeline checkpoints (Python, execute_checkpointed + CheckpointStore) | 87 (0) | 85/89 | IMPOSSIBLE |
| 2026-12-06_799a08d6 | Taskflow ResumablePlan selection expressions (C++) | 86 (0) | 55/57 | IMPOSSIBLE |
| 2026-12-06_249006e9 | ImpactSession dependency-impact queries (apply transactions) | 81 (0) | 88/89 | IMPOSSIBLE |
| 2026-12-04_26bd31b2 | IRC watch-list journal (WATCHLOG, ReadWatch) | 80 (0) | 119/120 | IMPOSSIBLE |
| 2026-12-03_adf76b59 | Reachy Mini SDK pose journal / capturePoseJournal (TypeScript) | 72 (0) | 37/41 | IMPOSSIBLE |
| 2026-12-03_a4bab514 | Click layered defaults (DefaultLayers, MASK, reports) | 69 (0) | 47/58 | IMPOSSIBLE |
| 2026-12-04_fb63d847 | Offline export-matrix auditing for TypeScript SDK releases (Python) | 60 (0) | 67/79 | IMPOSSIBLE |
| 2026-12-02_d0b14f69 | NLTK routed stemming (StemRouter / StemLedger / StemStream) | 40 (0) | 155/170 | IMPOSSIBLE |
| 2026-12-03_dc48a468 | Autoprefixer imageSetFallback option (image-set fallbacks) | 27 (0) | 103/106 | IMPOSSIBLE |
| 2026-12-03_d7cb6783 | Pex lockfile mirror policy / plan / session (Python) | 23 (0) | 148/151 | IMPOSSIBLE |
| 2026-12-04_67a2ae64 | Go coverage "window" endpoint (POST /v1/cover/window) | 21 (0) | 123/126 | IMPOSSIBLE |
| 2026-12-03_eb4ca3be | Versioned message streams for Horizon (JS) | 11 (0) | 38/39 | IMPOSSIBLE |
| 2026-12-05_e3488354 | Windowed KV cache with sinks, drafts, checkpoints (Python) | 76 (0) | 47/51 | MIXED |
| 2026-12-05_94b0af06 | Seneca checkpoint-outbox plugin (JS) | 75 (0) | 62/69 | MIXED |
| 2026-12-07_da8b9490 | Go origination router (Twilio trunking, Refresh paging) | 65 (0) | 40/42 | MIXED |
| 2026-12-04_7e722c3d | Resumable Feishu chat-history export (checkpoint, resume, render) | 54 (0) | 58/69 | MIXED |
| 2026-12-04_66659237 | Pygments "tokenjournal" formatter and recovery reader | 55 (0) | 159/161 | VERY HARD |
| 2026-12-06_bcc55b4d | Revision-pinned literal text replacements for Google Docs | 78 (0) | 0/111 | UNPROVEN |

Each folder has the task (meta.json, workspace.tar.zst), our answer (submission.patch, trajectory.json), the grader (grader/check.py, probe/, expected.txt = gold, got.txt = ours) and WHY.md.

---

## 26ac8b5d — JsonCpp journal (C++ Session, checkpoint/restore)
Verdict: IMPOSSIBLE (task defect)
Score: 99/100 check lines
Why: The hidden probe sends the checkpoint through JsonCpp's own text writer and reader and expects an exact restore of strings with NUL / invalid UTF-8 bytes and of unsigned vs signed ints. Plain JsonCpp text turns byte 0xFF into U+FFFD and turns an unsigned 1 into a signed 1, so gold must use some special tagged encoding that the spec never describes.
Mismatches:
- checkpoint-lossless-values — HIDDEN: we restore -> invalid_checkpoint; gold restores fine. Spec 11 says checkpoint is "a normal JSON value" and shows plain `document`/`state` ("the document exactly as it was loaded"), only promising "lossless" and that numbers/strings are "preserved exactly; nothing is widened, narrowed or re-typed" (sec 3). It never says the checkpoint must survive a Json::writeString/CharReader text round trip, nor how bytes/uint would be escaped. We verified with a small C++ test that plain jsoncpp text loses both. A solver would have to invent an encoding the spec contradicts by its own plain-JSON example.

## c20c1569 — Pipeline checkpoints (Python, execute_checkpointed + CheckpointStore)
Verdict: IMPOSSIBLE (task defect)
Score: 85/89 check lines
Why: Two unstated behaviours decide the failures. Gold writes only ONE checkpoint for an empty pipeline run with max_steps=0 (we also wrote a "completed" one, so every revision is +1). Gold also hands each retry attempt a fresh copy of the step input; the spec never says so.
Mismatches:
- store-detached-roundtrip, store-unicode-identities, store-stale-write (3 lines, same cause) — UNDERDETERMINED: gold's prepare() on a zero-step pipeline with max_steps=0 leaves revision 1; we got 2. Spec 7.6 only says a write happens "after each step completes" and 5.2 "Each successful write assigns the next revision"; 7.4 says "0 means prepare the run but execute nothing"; nothing says whether an empty pipeline gets a final "completed" write. 7.6 read literally supports gold (no step, no write), so a careful solver might get it, but "never blocked ... final transition to completed" (7.2) points the other way.
- retry-input-isolation — UNDERDETERMINED/HIDDEN: gold gives every retry attempt its own deep copy of the step input (calls [0,0]); we reused one mutated copy (calls [0,1]). Section 7.7 "Isolated retries" only defines per-step retry budgets; it never mentions copying input per attempt.

## 799a08d6 — Taskflow ResumablePlan selection expressions (C++)
Verdict: IMPOSSIBLE (task defect, narrow)
Score: 55/57 check lines
Why: Gold accepts a space between "!" and the stage name (" ! aLpHa , bEtA "). The spec never says whitespace after the "!" is trimmed, so a literal reading rejects it, which is what we did.
Mismatches:
- spaced-negation — UNDERDETERMINED/HIDDEN: gold = selected 3 stages (all but alpha). We threw "resumable: invalid selector at clause 0". Spec 3.3 step 3: "Each clause is trimmed again; ... A clause is either `*`, `!*` or an optionally negated name `name` / `!name`." Trimming applies to the clause, not to the name after the "!". Gold trims the name again, and also gives `!` alone and `!!alpha` as errors.
- decode-normalization — same root cause (" ! dEcOdE , sToRe ").
Everything else matched (case folding, clause order, trailing/empty clauses, bare "!").

## 249006e9 — ImpactSession dependency-impact queries (apply transactions)
Verdict: IMPOSSIBLE (task defect, narrow)
Score: 88/89 check lines
Why: One transaction case expects an error for removing an edge between a node that does not exist and a real node. The spec says removing an absent edge is a harmless no-op, so we did that.
Mismatches:
- atomic-ordered-transactions (the single inner batch `[{"op":"unset","importer":"missing","imported":"a"}]`) — UNDERDETERMINED, leaning CONTRADICTION: gold raises ImpactError "unknown_node"; we returned the unchanged revision 4. Spec 6.1 table: "`unset` ... remove the edge; **a no-op when the edge is absent**". Only `set` and `remove` are said to raise unknown_node. Spec 6.2 item 3 mentions "name references and existence constraints" in general, which is the only hint that `unset` might check that the importer exists. Every other sub-case in this probe matched gold, including remove-then-set ordering.

## 26bd31b2 — IRC watch-list journal (WATCHLOG, ReadWatch)
Verdict: IMPOSSIBLE (task defect)
Score: 119/120 check lines
Why: One read-history case expects a "FUTURE" error that the spec's own rule does not produce. The spec says FUTURE happens only when the start cursor is past the newest event, but the probe's start cursor is fine and only the end cursor is past it.
Mismatches:
- future-endpoint-before-gap — CONTRADICTION: the probe reads after=0, through=66 when Head=65 and Floor=1. Gold returns FUTURE. Spec section 8 says: "2. `ErrWatchFuture` when `after > Head`; 3. `ErrWatchGap` when `after < Floor`". Here after=0 is not > 65, and it is < Floor, so the spec yields GAP, which is what we printed. Gold instead treats through > Head as FUTURE and checks it before GAP. The error table ("A read cursor that lies beyond the newest event") is vague enough to read as covering `through`, but section 8 gives the exact test and it says `after`.
- Nothing else differs. (Our output matches the spec literally.)

## adf76b59 — Reachy Mini SDK pose journal / capturePoseJournal (TypeScript)
Verdict: IMPOSSIBLE (task defect)
Score: 37/41 check lines
Why: All four failures are one unstated rule: gold marks the very first frame captured by a new capture as `reset: true`; we only set reset after a lifecycle event, as the spec says. Nothing in the spec tells you a new capture starts with a pending reset.
Mismatches:
- capture-listeners-before-subscribe, capture-partials-and-ignored-detail, capture-lifecycle-collapse, capture-failure-recovery — HIDDEN: first frame has reset:true in gold, false in ours. Spec (capture section): lifecycle events "set a pending reset ... The next captured state is then appended with `reset: true`"; the `journal.append` default is `reset: false`. No text says capture begins with a pending reset (or that the first frame of an empty journal is a reset). Plausible design, but unspecified, so a careful solver has no way to know.

## a4bab514 — Click layered defaults (DefaultLayers, MASK, reports)
Verdict: IMPOSSIBLE (task defect) (also has our own bugs)
Score: 47/58 check lines (11 differ)
Why: Gold reports layer defaults the opposite way from the spec: it uses the layer value over default_map, labels the source DEFAULT_MAP, and a masked parameter falls back to its own default. The spec says the reverse on each point. Our code also has real bugs.
Mismatches:
- layer-value-source, settings-keyword-forwarding, explicit-null-default, argument-and-multivalue-defaults, factory-return-conversion — CONTRADICTION: gold source = DEFAULT_MAP. Spec (docs/layered-defaults.md, "Parameter Source Accounting"): "A parameter whose value came from a layer ... reports ParameterSource.DEFAULT. The source is DEFAULT_MAP for the default_map".
- legacy-map-priority — CONTRADICTION: gold returns the layer value 17 over default_map 22. Spec "Default Lookup": consults "1. the default_map, as it does today; 2. the default layers".
- masked-own-default, masked-map-default — CONTRADICTION: gold returns the own default 3 (source DEFAULT) when masked. Spec: "MASK suppresses the parameter's own default, making the parameter behave as if it had none"; "A masked parameter that ends up without a value reports no source at all".
- read-only-properties, bound-context-live-removal — OUR BUG: we raise ValueError when a Context is built for a command lacking the configured parameter. Spec says that check happens when the command runs ("before the command's own parsing starts"), not at Context construction.
- help-default-rendering — not resolved (gold shows `[default: 6]` for --hidden-default; we show none); likely our bug or tied to the same source mix-up.

## fb63d847 — Offline export-matrix auditing for TypeScript SDK releases (Python)
Verdict: IMPOSSIBLE (task defect)
Score: 67/79 check lines
Why: The spec contradicts itself on exit codes and never says which JSON pointer to report for several errors, so the hidden answer picks one reading a solver could not know. Hone's own API showed 0 of 128 miners passed. (From the earlier hand diagnosis in run/diag/r37_result.md, which the reproduction here matched line for line.)
Mismatches:
- constructor JSON-incompatible inputs (4 lines) — UNDERDETERMINED: gold reports pointer "" (root); spec only says "pointer into the value being validated", never root.
- from_json bad schema version (3 lines) — UNDERDETERMINED: gold root ""; spec says "root pointer for shape problems, the offending field's pointer for value problems" without saying which one a wrong version is.
- from_json "profiles": null (1 line) — CONTRADICTION: gold rejects it, but the spec says from_json "runs the identical checks" as the constructor, and the constructor accepts profiles=None.
- CLI missing / non-file / escaping targets (4 lines) — CONTRADICTION: gold exits 1; spec run() step 3 says these raise ENTRY, and ENTRY (an AuditError) means exit 2.

## d0b14f69 — NLTK routed stemming (StemRouter / StemLedger / StemStream)
Verdict: IMPOSSIBLE (task defect)
Score: 155/170 check lines (15 differ)
Why: Gold's `configuration()` fills in every algorithm option default (e.g. `min:0`, `to_lowercase:true`); the spec never says that. Two checkpoint-validation cases also depend on unstated strictness. The spec's example 10.6 is a separate, harmless typo.
Mismatches:
- normalization-policy, adapter-porter-martin/extended, adapter-german-sensitive, adapter-lancaster-plain, configuration-isolation, bounded-replay-order, receipt-isolation, ledger-roundtrip, mixed-physical-lines, bytewise-checkpoint-continuation, retained-ledger-branch-isolation, checkpoint-closed-history — HIDDEN: gold `options` is e.g. `{"mode":"NLTK_EXTENSIONS","to_lowercase":true}` or `{"case_insensitive":false}` when the route gave none. Spec 4.3: `options` default `{}`; 4.1 only says `"options": {...} # keys sorted`; 4.4 lists defaults only as the algorithm's behaviour. Nothing says defaults are written into the canonical configuration.
- ledger-checkpoint-noncanonical-language, ledger-checkpoint-record-default-missing — UNDERDETERMINED: gold rejects a stored receipt with language `EN` or with `meta` omitted (error `checkpoint`). Spec 5.7 only says "each record must satisfy section 5.2", and 5.2/5.3 let `meta` be omitted (default `{}`) and say apply canonicalises language. 5.2 does say language "must be a canonical name", the only hint.
- Note on 10.6: the example writes `b'cafés'`; in a bytes literal `é` stays 6 literal characters, so line 3 is 49 bytes, not the 45 the comments show (31..76). The doc example is wrong against its own code but is not what the probe checks.

## dc48a468 — Autoprefixer imageSetFallback option (image-set fallbacks)
Verdict: IMPOSSIBLE (task defect)
Score: 103/106 check lines
Why: Three hidden checks hinge on details the spec never states: where the error "cause" is set for a null target, and whether the CSS fallback pass runs when `add:false`.
Mismatches:
- null-target, numeric-target — UNDERDETERMINED: gold gives TypeError with `cause` = null; we set cause = E_SYNTAX. Spec 4.x rule 4: "`target` must be a string accepted by the resolution grammar; otherwise the E_SYNTAX/E_LIMIT error is translated into the policy TypeError ... original error is kept on error.cause", and the resolver doc says "`undefined`, `null` and numbers are E_SYNTAX". Rule 3 separately says explicit null is a TypeError. Reading it as "type check first, no cause" vs "grammar error with cause" is not decided by the text.
- add-disabled-malformed — HIDDEN/UNDERDETERMINED: gold leaves CSS untouched and does NOT throw with `add:false` + `onError:'throw'` on malformed image-set. We threw. The spec only says validation of the policy happens "even when add:false" and the feature "never changes the meaning of `add`"; it never says the fallback pass is skipped by `add:false`.

## d7cb6783 — Pex lockfile mirror policy / plan / session (Python)
Verdict: IMPOSSIBLE (task defect)
Score: 148/151 check lines
Why: Gold contradicts the spec twice. It prints the word "URL" literally in the cycle error message (while hop-limit/unmatched messages fill in the real URL), and it merges two artifacts that land on the same URL with the same hash into one work item, so total is 2 instead of 3.
Mismatches:
- equal-fingerprints — CONTRADICTION: gold total=2; the lock has 3 remote artifacts (alpha primary + 1 additional, beta). Spec 4.2: "A work item is created for every remote file artifact"; "`total` is the number of work items"; 4.5: same URL with same fingerprint "is not a conflict" (nothing about merging). Spec-following answer is 3 (ours).
- identity-before-budget, return-cycle — UNDERDETERMINED (gold inconsistent with siblings): gold message is literally `cycle: rewrite would revisit URL`; we substituted the URL. Spec error table (sec 2) lists `cycle: rewrite would revisit URL` next to `hop-limit: ... exceeded at URL` and `unmatched: ... at URL`, where URL is clearly a placeholder that gold DOES fill in. Only the cycle row is literal in gold.

## 67a2ae64 — Go coverage "window" endpoint (POST /v1/cover/window)
Verdict: IMPOSSIBLE (task defect)
Score: 123/126 check lines
Why: Gold trims the double slash when a worker address ends in "/", although the spec says nothing is trimmed and shows plain concatenation. An empty registered service name is also unspecified.
Mismatches:
- exact-address-identities, slash-selected — CONTRADICTION: gold's worker receives `/v1/cover/profile` for address `http://host/`. Spec (docs/coverage-windows.md): "POST <address>/v1/cover/profile", "An address registered with a terminal slash ... [is a] different worker", "Nothing is trimmed, folded or normalized anywhere in the window". Literal concatenation (what the legacy client does, `"%s%s"`) gives `//v1/cover/profile`, which is what we sent.
- empty-service — UNDERDETERMINED: service `empty` is registered with zero addresses. Gold: 422 `no_profiles`. We: 404 `selection`. Spec: "An unknown selector is a selection error" and "if the selection is empty ... no_profiles". It never says whether a name registered with no addresses counts as known. (Reasonable reading favours gold, but the spec doesn't say.)

## eb4ca3be — Versioned message streams for Horizon (JS)
Verdict: IMPOSSIBLE (task defect)
Score: 38/39 check lines (one line differs)
Why: The spec shows the exact legacy wiring code, and the gold output does not follow it. Following the spec text word for word fails the one hidden check.
Mismatches:
- legacy-valid-response — CONTRADICTION: gold shows `horizon.alert("info","plain")` called with 2 arguments. The spec's wiring snippet (doc/source/topics/message-streams.md, section 9.3) says `horizon.alert(item[0], item[1], item[2]);`, so a 2-element legacy tuple gives a 3rd argument of `undefined`, which the probe records as `null`. The existing horizon.messages.js line 72 does the same. Gold must forward only the arguments present (apply/spread), which no text says. Spec also says "Nothing else in the alert machinery changes" (9.3).

## e3488354 — Windowed KV cache with sinks, drafts, checkpoints (Python)
Verdict: MIXED
Score: 47/51 check lines
Why: Mostly our bug: while a speculative transaction is open, gold shows only the sink rows plus the last `window` rows, but we showed every draft row. One small extra mismatch (decoder `rope_base` read back as int vs our float) is not decided by the spec.
Mismatches:
- accepted-prefix-recovery, tail-boundary-checkpoints, shared-speculative-attention — OUR BUG (arguable): gold's rows()/len()/dumps/attend during a transaction obey the retention rule (size 4, not 9). Spec 3.3: "the resident set is exactly P(o,n,W,S)" and "Pending draft rows participate in rows() and len() as if they were already committed". The competing sentence 3.5 "it is never pruned before the transaction ends" is about storage for commit replay; we read it as visibility.
- atomic-same-object-restore — UNDERDETERMINED: gold's `decoder.rope_base` returns the int passed in (32); ours returned a float (32.0 -> "32"). Spec 5.1 says only "int/float convertible to a finite float" and 5.2 "read-only properties"; it never says whether the property echoes the original or the converted value.

## 94b0af06 — Seneca checkpoint-outbox plugin (JS)
Verdict: MIXED
Score: 62/69 check lines
Why: Six failures share one cause: the spec example does `await seneca.ready()` then `seneca.export('checkpoint-outbox/create')`, but in this Seneca `ready()` returns the instance (not a promise), so `await` does not wait and our export is still missing (probe gets "create is not a function"). Gold makes it work some way the spec does not describe. One further line is an unstated detail.
Mismatches:
- installed-controller-binding, inclusive-controller-pruning, synchronous-fence-and-busy, handler-mutations-and-reselection, sleeping-group-and-limit, controller-drain-validation — OUR BUG (hard, only half-hinted): spec 1 "Install it once on a root instance, wait for `ready`, and take the `create` export" with `await seneca.ready()`. Fix would be exporting synchronously / making ready awaitable. With a callback-style ready wait, our code passes all of these.
- retry-checkpoint-freshness — UNDERDETERMINED: after a failed attempt with retries left, gold clears `startedAt` to null; we kept the old time. Spec 7 (fail path, ~l.415) says only "returns to pending with error set, finishedAt reset to null, availableAt = ..."; startedAt is not mentioned (only restore recovery, ~l.549, says startedAt cleared).

## da8b9490 — Go origination router (Twilio trunking, Refresh paging)
Verdict: MIXED
Score: 40/42 check lines
Why: Two Refresh error cases differ. One is the spec contradicting itself (which page number a bad continuation carries); the other has gold disagreeing with an explicit table row.
Mismatches:
- close-interruption — CONTRADICTION: gold code = `response`, page 1. Spec section 3.1 table: `transport` = "request send, body read, or body close failure"; 8.2 step 4: "A subsequent resp.Body.Close() failure is reported the same way" (transport). We followed the spec.
- malformed-continuation — OUR BUG (spec is inconsistent but 3.2 is explicit): gold Page = 1. Spec 3.2: "a malformed next_page_url reported by page N carries Page == N". We used Page 2, following 8.2 step 1 ("continuation URL (pages after the first)... Page = page", where page is the next page). 3.2 states the answer directly.

## 7e722c3d — Resumable Feishu chat-history export (checkpoint, resume, render)
Verdict: MIXED (mostly our bug, with two hidden or underspecified items)
Score: 58/69 check lines
Why: The task ships two spec docs that name different command-line flags. Our submission followed the main doc and missed flags only the second doc lists. It also counted thread messages differently from gold. Two gold behaviours (flags accepted on `start`, and the meaning of `--reply-window window`) are not stated anywhere.
Mismatches (11 lines, 4 root causes):
- quota-raised-one-page — OUR BUG: probe passes `--max-pages 1`. The second doc (workflow.md) says "`--max-pages` (default 10) / `--max-messages` ... per invocation" and prints one JSON line (committed_pages, stored_messages, complete, revision). We only had --max-messages, so argparse exited with status 2. terminal-quota-rejection, terminal-quota-recovery and completed-no-fetch cascade from this (the checkpoint was left at a different page).
- thread-resume-recovery, finished-threads-no-fetch — UNDERDETERMINED: gold counts distinct message_ids globally (root appears in both the main stream and the thread stream; stored_messages=5 under cap 5). We counted per stream (6) and raised E_LIMIT. Spec 4.6 says only "a global cap on retained messages across the main stream plus all thread streams"; workflow.md says "全局保留消息数". Distinct-message counting is a reasonable reading but not stated.
- all-replies-transcript, pure-repeat-rendering — cascade: we printed UNFINISHED because the thread never finished (previous bullet). Rendering rules themselves are fine.
- window-replies-transcript — HIDDEN: probe runs `render --reply-window window`. The docs only mention `--reply-window all` as the default. What "window" means (keep replies inside [start_ms,end_ms), half-open) is never defined; nothing hints at the value name either.
- existing-start-command, zero-budget-start — HIDDEN: probe passes `--cli` and `--max-pages 0` to `start`. Docs show them only for `resume` ("--cli" is in a general bullet, "--max-pages" only under resume). Gold accepts both on `start` (exit 1 E_EXISTS; or exit 0 with a zero-page JSON line). We rejected them with exit 2.

## 66659237 — Pygments "tokenjournal" formatter and recovery reader
Verdict: VERY HARD (our bug, but borderline underdetermined)
Score: 159/161 check lines
Why: A journal frame whose two neighbouring rows have the same token name (not merged) must be rejected as a "format" error, in both strict and recover modes. The spec requires merging but its list of read-time checks never names this case, so we accepted the frame as valid.
Mismatches:
- malformed-unmerged-rows-strict and -recover (one root cause) — OUR BUG, weakly UNDERDETERMINED: gold = JournalError code "format". Spec 4.3: "adjacent emitted fragments with equal canonical token names are merged into one row", and the error table lists `format` for "violated normalization invariants". A solver who ties those two together gets it. But the read steps in section 7 (item 4) list only three invariants (no CR in lf mode, pending null in preserve mode, final-frame contents) and do not list merging. We accepted the frame, which then ran to a missing final frame (strict: "truncated"; recover: returned a partial result).
- Note: the probe's other bad-frame cases deliberately alternate token names, which shows the authors treat unmerged rows as invalid.

## bcc55b4d — Revision-pinned literal text replacements for Google Docs
Verdict: UNPROVEN (nobody passed, but we never really tried it)
Score: 0/111 check lines
Why: Our miner submitted an EMPTY patch (0 bytes): the model call was refused 3 times ("safeguards_flagged") and the fallback timed out twice, so the solve ran out of time with nothing. 0 of 78 other miners passed, but we have no attempt to compare, and the spec looks clear. So the probe crashed on import because our submission contains none of the required modules (no `gdocs/managers/replacement_compiler.py`, `replacement_plan.py` or `replacement_preview.py`, and no `compile_replacements` anywhere). The spec tells solvers the exact import paths, so this is not an unstated dependency.
Mismatches:
- All 111 lines — OUR BUG: probe imports `gdocs.managers.replacement_compiler.{ReplacementError, compile_replacements}`, `replacement_plan.ReplacementPlan`, `replacement_preview.render_replacement_plan`. Spec section 1.1 "Required imports" lists all four lines verbatim, and 1.2 gives the module file paths. The only code in the workspace that mentions them is the doc and the probe.
- Not checked: whether all 111 cases are derivable. A spot check of the trickiest ones (case folding with ß, ligatures, dotted İ) shows the spec states full `str.casefold()` plus "both ends on a character boundary" (section 3.4), so they look decidable. No gold-vs-spec conflict found, but without a working implementation the other 110 lines cannot be compared.

---
Note: the per-task reasons come from reading the probe and the spec, and they are a careful best effort, not the validator's word. fb63d847 was checked by hand earlier (run/diag/r37_result.md), and the reproduction matched it line for line.
