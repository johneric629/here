# 249006e9 — ImpactSession dependency-impact queries (apply transactions)
Verdict: IMPOSSIBLE (task defect, narrow)
Score: 88/89 check lines
Why: One transaction case expects an error for removing an edge between a node that does not exist and a real node. The spec says removing an absent edge is a harmless no-op, so we did that.
Mismatches:
- atomic-ordered-transactions (the single inner batch `[{"op":"unset","importer":"missing","imported":"a"}]`) — UNDERDETERMINED, leaning CONTRADICTION: gold raises ImpactError "unknown_node"; we returned the unchanged revision 4. Spec 6.1 table: "`unset` ... remove the edge; **a no-op when the edge is absent**". Only `set` and `remove` are said to raise unknown_node. Spec 6.2 item 3 mentions "name references and existence constraints" in general, which is the only hint that `unset` might check that the importer exists. Every other sub-case in this probe matched gold, including remove-then-set ordering.
