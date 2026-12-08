# ModelFoundry local reference

A runnable, dependency-free starting point for the ModelFoundry brief. It implements a **character bigram model**, not an LLM. Its CPU training computes transition counts from registered text; the independently supplied evaluation text measures next-character accuracy. This demonstrates a real lifecycle and does not claim the requested enterprise platform is complete.

## Run

Requires Python 3.10 or later. From the repository root:

```powershell
$env:MF_TOKEN = 'choose-a-local-secret'
python apps/api/main.py
```

Open http://127.0.0.1:8000 and enter the token. If `MF_TOKEN` is unset, the token is `local-development-token`. The server binds to loopback by default. `MF_PORT`, `MF_HOST` and `MF_DB` configure the listener and SQLite path. Never expose this development server publicly: the shared token, no TLS, no RBAC, no quota enforcement, and no isolation make it inappropriate for production.

Create a project, register training text and license, submit a job, refresh until a model appears, evaluate with separately prepared text, approve, deploy, and generate. To exercise rollback, train and approve a second model, deploy it, then roll back its active deployment. The model is a deterministic character generator; its output is not evidence of LLM performance. The evaluation threshold of 0.10 is an example of a mechanical gate, not a meaningful production release policy.

Run the local integration test with `python -m unittest discover -s tests -v`. It creates a temporary SQLite database and exercises authentication, idempotency, actual training, evaluation, gate enforcement, deployment, inference and rollback.

## Architecture

The HTTP process hosts both control plane and an in-process background worker. SQLite holds dataset text, model artifacts, metadata, audit and job transitions. Jobs use validated, fixed execution logic; no arbitrary commands are accepted. Dataset and artifact SHA-256 checks verify integrity. Worker interruption marks in-flight jobs failed on restart. A project has one active deployment and rollback records a new deployment pointing at the preceding model. The browser reads actual API records; no demo records are seeded.

The single-process worker and shared database are intentional local-only simplifications. Concurrent server processes are unsupported. Datasets have no versioned partition management, privacy filtering or access control. Evaluation text is supplied by the user and must be held out independently. The UI stores its token in the page for the current session; it is not an identity system. Request logs omit prompts, but datasets and artifacts are stored as plaintext. Backup consists of stopping the server and copying the SQLite file; restoration is untested.

## Scope and milestones

1. **Local lifecycle foundation (implemented):** project, immutable dataset registration, CPU bigram training, evaluation, manual approval, inference, rollback and audit.
2. **Control plane:** FastAPI/OpenAPI, PostgreSQL/Alembic, identity provider, RBAC, tenant isolation, rate limits, pagination and durable queue. Not implemented.
3. **ML data plane:** approved SFT/LoRA/QLoRA, preference optimization, RL, distillation and quantization templates; GPU scheduling, checkpointing, retries, quotas, artifact store and real MLflow integration. Not implemented.
4. **Evaluation:** licensed benchmarks, sandboxed code execution, bias analysis, confidence intervals, human review and configurable release gates. Not implemented.
5. **Production serving:** private vLLM gateway, streaming, admission control, deterministic router, deployment orchestration and capacity planning. Not implemented.
6. **Operations:** Docker Compose, Kubernetes/Helm, metrics/tracing, Grafana, load tests, security controls, CI and incident exercises. Not implemented or validated.
7. **Project artifacts:** actual benchmark reports, case study, interview questions, slides, demonstration scripts and evidence-backed resume bullets. Not delivered.

The provided machine reported an NVIDIA RTX 3050 with 6 GiB VRAM. Docker and the Python ML dependencies were not installed when inspected. No GPU workload, external benchmark, container, Kubernetes deployment, performance test or security assessment has been run. See [verification](reports/verification.md).
