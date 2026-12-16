# Implementation diagrams

These diagrams summarize the current OpenSkyRUA implementation. They are rendered
with the optional [Mermaid CLI](https://github.com/mermaid-js/mermaid-cli); it is
not a runtime dependency.

| Source | Rendered |
|---|---|
| [`rua-lite-architecture.mmd`](rua-lite-architecture.mmd) | [`rua-lite-architecture.png`](rua-lite-architecture.png) |
| [`rua-lite-live-flow.mmd`](rua-lite-live-flow.mmd) | [`rua-lite-live-flow.png`](rua-lite-live-flow.png) |

Regenerate them from the repository root:

```bash
npx --yes @mermaid-js/mermaid-cli \
  -i docs/diagrams/rua-lite-architecture.mmd \
  -o docs/diagrams/rua-lite-architecture.png \
  -b white --size 2000 -s 1.5

npx --yes @mermaid-js/mermaid-cli \
  -i docs/diagrams/rua-lite-live-flow.mmd \
  -o docs/diagrams/rua-lite-live-flow.png \
  -b white --size 2000 -s 1.5
```

The architecture diagram shows the two runtimes and the components they share.
The Live flow diagram shows the plan/event lifecycle, including operator
steering, the serialized actuator worker, and finalization.
