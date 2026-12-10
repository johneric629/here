# da8b9490 — Go origination router (Twilio trunking, Refresh paging)
Verdict: MIXED
Score: 40/42 check lines
Why: Two Refresh error cases differ. One is the spec contradicting itself (which page number a bad continuation carries); the other has gold disagreeing with an explicit table row.
Mismatches:
- close-interruption — CONTRADICTION: gold code = `response`, page 1. Spec section 3.1 table: `transport` = "request send, body read, or body close failure"; 8.2 step 4: "A subsequent resp.Body.Close() failure is reported the same way" (transport). We followed the spec.
- malformed-continuation — OUR BUG (spec is inconsistent but 3.2 is explicit): gold Page = 1. Spec 3.2: "a malformed next_page_url reported by page N carries Page == N". We used Page 2, following 8.2 step 1 ("continuation URL (pages after the first)... Page = page", where page is the next page). 3.2 states the answer directly.
