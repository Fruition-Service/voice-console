# Packs

`packs/<client>/<pack>/` holds a declarative industry pack (PRD FR-2):

```
pack.yaml       meta, persona, flow, knowledge, rules, connectors, pacing, analytics, voice settings
lines.yaml      first message, disclosure, transfer, close, fallback, handoff (HUMAN EDITS ONLY)
knowledge/      source documents for ingest
tests/          ElevenLabs simulation scenarios
```

Published versions are immutable. `lines.yaml` and rules are protected paths. Planned packs:
`client-a/` (pilot) and `demo/` (proves a second pack runs with zero core changes).
