# a4bab514 — Click layered defaults (DefaultLayers, MASK, reports)
Verdict: IMPOSSIBLE (task defect) (also has our own bugs)
Score: 47/58 check lines (11 differ)
Why: Gold reports layer defaults the opposite way from the spec: it uses the layer value over default_map, labels the source DEFAULT_MAP, and a masked parameter falls back to its own default. The spec says the reverse on each point. Our code also has real bugs.
Mismatches:
- layer-value-source, settings-keyword-forwarding, explicit-null-default, argument-and-multivalue-defaults, factory-return-conversion — CONTRADICTION: gold source = DEFAULT_MAP. Spec (docs/layered-defaults.md, "Parameter Source Accounting"): "A parameter whose value came from a layer ... reports ParameterSource.DEFAULT. The source is DEFAULT_MAP for the default_map".
- legacy-map-priority — CONTRADICTION: gold returns the layer value 17 over default_map 22. Spec "Default Lookup": consults "1. the default_map, as it does today; 2. the default layers".
- masked-own-default, masked-map-default — CONTRADICTION: gold returns the own default 3 (source DEFAULT) when masked. Spec: "MASK suppresses the parameter's own default, making the parameter behave as if it had none"; "A masked parameter that ends up without a value reports no source at all".
- read-only-properties, bound-context-live-removal — OUR BUG: we raise ValueError when a Context is built for a command lacking the configured parameter. Spec says that check happens when the command runs ("before the command's own parsing starts"), not at Context construction.
- help-default-rendering — not resolved (gold shows `[default: 6]` for --hidden-default; we show none); likely our bug or tied to the same source mix-up.
