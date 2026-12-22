# Kairos Adapter Pack

**Universal, capability-driven interoperability for Kairos models.**  
Python · local-first · Apache-2.0 (pack code only).

A shared model registry, capability manifests, deterministic gateway and configuration adapters for agentic harnesses. The pack is independent of model versions. New repositories can join using a compatible manifest rather than a model-specific code fork.

> **v0.2.0 — software preview.** No model weights are included. Native runtime support and real harness performance still require local validation. This project never grants new permissions to tools, never executes tool calls by itself, and does not claim universal compatibility with untested protocols.

## Current implementation

| Component | Status |
|---|---|
| 35 public Kairos repositories | Real HF inventory and schema-valid manifests (2026-12-22) |
| Registry discovery, compilation, publish planning | Implemented; protected publish via explicit apply |
| Chat Completions, Responses, Embeddings, Anthropic Messages | Native HTTP/SSE forwarding; tested with simulated upstreams |
| Multiple runtimes | Fixed administrator-configured routing by model alias, global/per-backend queues |
| Policy | Explicit endpoint restrictions, character budget, output token ceiling, optional-field transformations |
| Runtime presets | llama.cpp, Ollama, MLX, vLLM, OpenAI-compatible, Sytra Studio endpoint |
| Harnesses | Pi, Agensh, OpenCode, Cline, Roo Code, OpenHands, Aider, Codex, Claude Code, generic |
| Harness configuration | Generated examples/instructions, not end-to-end certified integrations |
| Diagnostics | Hardware inventory, model-list check, generation and synthetic tool probes, local suite report |
| HF publishing | Dry run complete; direct write denied by current connection; no remote model edits |
| Tests | 37 automated tests passed in development; no real model inference performed |

## Install

Python 3.11+ (no Rust). Clone this repository or extract the distribution ZIP. Run commands from the repository root, or pass `--registry /path/to/registry` before a command.

```bash
python -m venv .venv
# Activate the environment; on Windows PowerShell: .\.venv\Scripts\Activate.ps1
# On Linux/macOS: source .venv/bin/activate
python -m pip install -e '.[hf]'
kairos-adapters validate
kairos-adapters doctor
kairos-adapters harnesses
python -m unittest discover -s tests -v
```

If PowerShell activation is restricted, invoke `.\.venv\Scripts\python.exe` directly. No token is needed for offline validation and simulated tests.

## Connect a model already loaded in a runtime

Start a runtime that actually supports your checkpoint/quantization. The pack does not download or load weights. Check the runtime's model list:

```bash
kairos-adapters runtime --kind llama-cpp
```

Set the real model ID from that runtime instead of the illustrative alias below:

```bash
kairos-adapters configure --model Walkowicz/kairos-sophron-3.5-4b --runtime llama-cpp --runtime-id sophron-local --endpoints chat/completions responses --output gateway.local.json
kairos-adapters serve --config gateway.local.json
```

Only enable endpoints the runtime supports. The config generator checks the declared model kind but cannot certify the runtime. A GGUF adapter artifact may require a separate base checkpoint. Models declared as classifiers, for example Kairos PI 2.0, must not be treated as chat or embeddings merely to fit an API.

The local gateway uses port 8765. By default it binds to localhost. For a non-loopback bind, configure `KAIROS_GATEWAY_TOKEN` first; restrict access to a trusted network. Use TLS at a trusted proxy for remote access. The upstream token is separate; credentials are environment variables, never stored in manifests.

For multiple model endpoints review `examples/multi-runtime.json`, edit actual URLs/IDs and select only supported protocols. Each upstream has its own queue and credential environment variable; no client-supplied URLs are accepted. No transparent load balancing or automatic semantic model selection is performed.

## Generate harness configuration

For example:

```bash
kairos-adapters setup --harness pi --model Walkowicz/kairos-sophron-3.5-4b --context 4096 --output generated/pi
kairos-adapters setup --harness agensh --model Walkowicz/kairos-sophron-3.5-4b --context 4096 --output generated/agensh
kairos-adapters setup --harness opencode --model Walkowicz/kairos-sophron-3.5-4b --context 4096 --output generated/opencode
```

Use only a context limit supported by the loaded model. Generated files do not modify installed configurations; merge them manually after review. Use `--tools` only after a real tool probe (currently enables the OpenCode declaration). Some harnesses emit manual instructions rather than an importable config, because their settings format varies by version.

| Harness | Protocol expected | Output |
|---|---|---|
| Pi | Chat Completions | models.json |
| Agensh | Responses | shell environment example |
| OpenCode | Chat Completions | opencode.json |
| Cline, Roo Code, OpenHands | Chat Completions | provider setup instructions |
| Aider | Chat Completions | environment and invocation example |
| Codex | Responses | config.toml example |
| Claude Code | Anthropic Messages | environment example |
| Generic | Chat Completions | manual instructions |

For Agensh, use a gateway URL reachable from the Docker containers and a tested native Responses upstream. Follow the pinned Agensh version's official launch scripts and begin with one worker. For Claude Code, the selected runtime must support native Messages and the client version must allow the gateway; beta headers are rejected, rather than silently ignored. For Codex, unimplemented Responses features such as compaction are not emulated. A passthrough cannot magically add capabilities to a model or backend.

## Run the local validation suite

With the gateway and runtime running:

```bash
kairos-adapters test --model Walkowicz/kairos-sophron-3.5-4b --endpoint responses --report response-report.json
kairos-adapters test --model Walkowicz/kairos-sophron-3.5-4b --endpoint responses --tools --report tool-report.json
kairos-adapters suite --config gateway.local.json --tools --repeats 3 --report local-validation.json
```

The suite probes configured eligible endpoints, stores latency/response-shape outcomes, tests one synthetic two-turn tool loop and samples host resources before/after. It does not execute shell/MCP tools, run ProgramBench, verify actual checkpoint identity, or measure peak VRAM. Full harness and controlled real benchmarks remain a later stage. The RTX 3060 12 GB is the primary hardware target for local validation, starting with one active session.

## Manifest rollout: all current and future models

The inventory snapshot and 35 manifest files are versioned in `registry/`. Metadata is conservative: capability states are declared or unknown, not verified. The generator schema version is independent of software release version.

Offline dry-run:

```bash
kairos-adapters validate
kairos-adapters plan --snapshot registry/public-inventory.json --output plan.json
kairos-adapters publish --plan plan.json --report dry-run.json
```

Online discovery and approved publication:

```bash
kairos-adapters discover --snapshot registry/public-inventory.json
kairos-adapters generate --snapshot registry/public-inventory.json
kairos-adapters validate
kairos-adapters plan --output plan-online.json
kairos-adapters publish --plan plan-online.json
# Review the plan and authenticate with scoped HF write access before applying.
kairos-adapters publish --plan plan-online.json --apply --report publish-report.json
```

The public snapshot covers 35 eligible public repos; private repositories are excluded. The publisher checks manifest digests, repository IDs, current revisions and previous-file identity; writes only `kairos.json`, uses parent commit constraints and verifies content after upload. It refuses overwrite of unmanaged manifests. Nothing reenqueues weights or changes model cards, tags, licenses or IDs. A new HEAD requires a fresh plan. Downloads remain attributed according to Hugging Face's [counting rules](https://huggingface.co/docs/hub/models-download-stats); downloading only a manifest does not necessarily count as a model download.

GitHub Actions provide CI, daily read-only inventory proposals and explicit reviewed manifest publishing. Configure a protected `hf-publication` environment and its `HF_TOKEN` secret with minimum required write scope, plus branch restrictions and mandatory approval. Review the resulting inventory artifact and updated plan in a commit before applying. Do not enable unattended writes until the initial rollout succeeds.

## Development boundaries

- Models and quantizations remain independently licensed in their source repositories; Apache-2.0 applies only to this pack.
- No custom code from model repos is downloaded or executed.
- No automatic LoRA composition, inference weight loading, cross-protocol translation, generic classifier/memory execution, peak-VRAM profiler or full tool authorization engine.
- Runtime and harness profile instructions are version-bound proposals. No real harness has been certified yet.
- Protocol and policy tests use mocked upstreams. Actual meaning/quality of generated outputs is not proven by these tests.

## References

- [Hugging Face API](https://huggingface.co/docs/huggingface_hub/main/package_reference/hf_api)
- [Agensh reproduction guide](https://github.com/microsoft/Agensh/blob/main/REPRODUCE.md)
- [Pi models](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/models.md)
- [OpenCode providers](https://opencode.ai/docs/providers)
- [Cline providers](https://docs.cline.bot/provider-config/other-30-plus-providers)
- [Roo Code](https://roocodeinc.github.io/Roo-Code/providers/openai-compatible/)
- [Aider](https://aider.chat/docs/llms/openai-compat.html)
- [OpenHands](https://docs.openhands.dev/)
- [Codex config](https://developers.openai.com/codex/config-reference)
- [Claude Code gateway](https://code.claude.com/docs/en/llm-gateway)
- [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [Ollama Responses API](https://docs.ollama.com/api/openai-responses)
