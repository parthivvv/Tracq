## Learned User Preferences

- Prefer deep, long-horizon architecture and a best-in-class product direction over MVP-level patches and easy short-term fixes when shaping meaningful work.
- Use GPT for strategic review, specs, plans, and gap analysis; use Claude for implementation, with a concrete handoff artifact (plan, checklist, or spec) between the two.
- Favor cutting-edge quality; when a problem has strong open-source solutions, adopt or extend them and improve on them rather than shipping minimal custom replacements.
- A “world engine” or stress-test arena experience should exist alongside the core product (reuse shared pieces where it helps); treat it as a later track after the current product work.
- First pitch and early GTM skew toward startups; do not let enterprise-readiness sequencing overshadow the main product.
- When giving implementation guidance, avoid prescribing many redundant review rounds for every checkpoint.
- Expect implementers to be thorough and resist shortcut-style delivery (especially where depth and durability matter).
- Sees value in agentic onboarding: deep codebase comprehension, mapping agents and their roles, and surfacing where to add tracking when behavior is custom and would not be caught by default instrumentation—toward the simplest possible end-user experience.

## Learned Workspace Facts

- Agreed backend shape for early deployment is a modular monolith (single deployable) with Temporal-backed workers for durable background work, not a large day-one microservices split.
