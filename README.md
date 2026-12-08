<div align="center">

# ◈ ModelFoundry
### From dataset to deployment — a local model lifecycle laboratory

**Register → Train → Evaluate → Approve → Deploy → Roll back**

[Quick start](#quick-start) · [Architecture](#architecture) · [Live demonstration](#live-demonstration) · [Interview guide](docs/interview-guide.md) · [Roadmap](#roadmap)

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white) ![Runtime](https://img.shields.io/badge/runtime-standard%20library-2E7D68) ![Storage](https://img.shields.io/badge/storage-SQLite-4479A1?logo=sqlite&logoColor=white) ![Status](https://img.shields.io/badge/status-local%20reference-8B5CF6)

</div>

> **Project status:** This is a local, CPU-based reference implementation of a model lifecycle. Its real training algorithm is a character bigram model, **not an LLM**. It is not an enterprise-ready platform. Planned capabilities and untested infrastructure are identified below so that demonstrations and interview answers stay accurate.

## The idea

ModelFoundry explores how a model moves from a dataset to a controlled deployment. A browser connects to a versioned HTTP API; a background thread trains a small model; evaluation results support a manual approval decision; and deployment records allow a previous model to be restored. All records in the interface come from the local SQLite database.

| Working today | Planned, not implemented |
| :--- | :--- |
| Project and dataset registration with SHA-256 | Dataset partitions, privacy filtering and access control |
| CPU bigram training and job-state events | LLM fine-tuning, GPU workers, distributed jobs and durable queues |
| Held-out text evaluation and example release gate | Real LLM benchmarks, robust evaluation and configurable gates |
| Manual approval, local inference and rollback | vLLM, streaming, model routing and production deployments |
| Shared-token authentication and audit records | Identity provider, RBAC, tenant isolation and rate limiting |
| Standard-library integration test | CI, load tests, containers, Kubernetes and observability stack |

## Architecture

```mermaid
flowchart LR
    U[Researcher] --> W[Browser control center]
    W -->|Bearer token / REST| A[Local HTTP API]
    A --> D[(SQLite records)]
    A -->|Submit job| T[In-process worker thread]
    T -->|Read dataset and train| D
    T -->|Save model artifact and job events| D
    A -->|Evaluate and approve| D
    A -->|Deploy or roll back| D
    A -->|Generate with active model| W
```

The diagram represents the implementation in this repository, not a separate production infrastructure. The server and worker run in one process. SQLite stores the dataset text, model artifact, evaluation, deployment history and audit records.

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> VALIDATING
    VALIDATING --> STARTING
    STARTING --> RUNNING
    RUNNING --> CHECKPOINTING
    CHECKPOINTING --> SUCCEEDED
    QUEUED --> CANCELLED
    VALIDATING --> CANCELLED
    STARTING --> CANCELLED
    RUNNING --> CANCELLED
    VALIDATING --> FAILED
    STARTING --> FAILED
    RUNNING --> FAILED
    CHECKPOINTING --> FAILED
```

Job transitions and their events are recorded in SQLite. Cancellation is cooperative: the worker checks state at a transition, not during every character count. After process restart, unfinished jobs are marked failed rather than resumed.

## Quick start

Requires Python 3.10 or later. No packages or GPU are required.

```powershell
git clone https://github.com/harshalDharpure/ModelFoundry-Enterprise-LLM-Post-Training-Evaluation-and-Production-Deployment-Platform.git
cd ModelFoundry-Enterprise-LLM-Post-Training-Evaluation-and-Production-Deployment-Platform
$env:MF_TOKEN = 'choose-a-local-secret'
python apps/api/main.py
```

Open **http://127.0.0.1:8000**, enter the token and select **Connect and refresh**. Without `MF_TOKEN`, the development token is `local-development-token`. Optional settings: `MF_HOST` (default `127.0.0.1`), `MF_PORT` (default `8000`) and `MF_DB` (database path).

```powershell
python -m unittest discover -s tests -v
```

The integration test uses a temporary database and exercises authentication, job idempotency, two training jobs, evaluation, approval, deployment, inference and rollback. See [the verification report](reports/verification.md) for the tested environment and limits.

## Live demonstration

1. **Create a project.** Enter a name and select *Create project*.
2. **Register a dataset.** Enter training text and its license or provenance; register it under the selected project. The server stores the text and its SHA-256 hash.
3. **Train.** Select the dataset and submit a job. Refresh until its model appears. The worker counts adjacent character pairs and stores the resulting artifact.
4. **Evaluate.** Provide text kept separate from the training data. The metric is next-character accuracy; the interface does not independently enforce a held-out split.
5. **Approve and deploy.** The example gate requires a recorded evaluation with accuracy of at least 0.10 and a matching artifact checksum. Select *Approve*, then *Deploy*.
6. **Generate.** Enter a prompt. The active model repeatedly chooses its most frequent next character; ties are resolved deterministically.
7. **Roll back.** Train, evaluate and approve a second model. Deploy it, then select its active deployment and roll back. A new deployment record points to the previously active model.

The threshold is deliberately simple and is **not a meaningful production release standard**. The model has no understanding of language and the demonstration does not establish LLM performance.

## How the reference model works

For each adjacent pair of characters in the dataset, training increments a count. Given the current character, inference selects the most frequently observed following character. Evaluation compares that prediction with each next character in the supplied text; unseen contexts count as incorrect. For example, training on `abababab` produces transitions `a → b` and `b → a`. This is a small, explainable way to exercise the lifecycle without implying neural-network training.

```mermaid
sequenceDiagram
    actor User
    participant API as Local API
    participant DB as SQLite
    participant Worker as Worker thread
    User->>API: Register dataset
    API->>DB: Store text + SHA-256
    User->>API: Submit training job
    API->>DB: Record QUEUED
    API->>Worker: Start fixed training routine
    Worker->>DB: Check hash, record transitions, save artifact
    User->>API: Evaluate, approve and deploy
    API->>DB: Store evaluation and deployment history
    User->>API: Generate or roll back
```

## Repository map

```text
apps/api/main.py          HTTP API, SQLite schema, worker and reference model
apps/web/index.html       Browser interface
 tests/test_lifecycle.py  End-to-end lifecycle test
 docs/interview-guide.md  Interview questions and evidence-based answers
 reports/verification.md  What was actually verified
```

## Security and operational limits

This application is for local development only. It uses one shared token, plaintext local storage and no TLS, RBAC, tenant isolation, rate limiting or production queue. It binds to loopback by default; do not expose it publicly. The API limits request bodies and does not accept arbitrary executable commands; the model artifact and dataset checksums detect accidental changes, but do not protect against an attacker who can modify both data and hash. Logs omit prompts by default. Multiple server processes are unsupported. Stop the server before copying the SQLite database; backup restoration has not been tested.

## Roadmap

- **Control plane:** FastAPI/OpenAPI, PostgreSQL migrations, identity, RBAC and durable scheduling.
- **Model work:** real SFT, LoRA/QLoRA, preference optimization, distillation, GPU scheduling and checkpoint recovery.
- **Evaluation:** licensed benchmarks, sandboxed generated-code execution, confidence intervals and configurable release criteria.
- **Serving:** vLLM gateway, admission control, model routing, deployment orchestration and production rollback.
- **Operations:** Docker Compose, Kubernetes, metrics and tracing, load tests, security controls and CI.

These are design directions, not completed features. No GPU workload, external benchmark, container, Kubernetes deployment, load test or security assessment has been run. The [interview guide](docs/interview-guide.md) separates implemented behavior from proposed engineering choices.
