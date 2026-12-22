# Status v0.2.0 — 22/12/2026

- 35 public models inventoried; 35 schema-valid KMM manifests. Source revisions rechecked successfully. No private repository data included.
- Direct HF upload attempted against first eligible repository, with parent revision and absent manifest checked. HF rejected write access. No model repository changed.
- 37 tests passed (unit, mock HTTP upstream, synthetic tool calls and mock Hub publication).
- Expanded gateway: native multi-upstream routing, per-backend/global queues, native Messages/Responses/chat/SSE and explicit model-specific policy.
- Nine named harness profile generators plus generic; some manual configuration guides. Runtime presets for six runtime types. Config generator, runtime list probe and bounded local suite.
- Full inference, artifact attestation, real harness execution, VRAM performance measurements, specialized auxiliary adapters and complete protocol conversion are not certified.
- Public Apache-2.0 project authorized. Code in Python.
