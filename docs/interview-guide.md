# ModelFoundry interview guide

This guide is grounded in the current repository. **Implemented** describes behavior in the code; **planned** describes a design direction, not completed work. Interviewers can ask beyond these questions, so use the answers to understand the tradeoffs rather than memorize claims. Try the [demonstration](../README.md#live-demonstration) and inspect [the code](../apps/api/main.py) before discussing it.

## Project and architecture

1. **What is ModelFoundry?** A local reference for a model lifecycle: register data, train a character bigram model, evaluate, manually approve, deploy, infer and roll back. It is a foundation, not the requested complete LLM platform.
2. **What problem does it illustrate?** It connects artifacts, evaluation and deployment decisions so that a model's lifecycle is observable and repeatable on one machine.
3. **Is this an LLM?** No. It counts adjacent characters and uses the most frequent next character. It has no transformer, learned embeddings or neural network.
4. **Why use a small reference model?** It enables a real training and deployment workflow on a CPU without external dependencies. The tradeoff is that it does not validate LLM engineering.
5. **What are the main components?** A static browser UI, a Python standard-library HTTP server, an in-process background thread, and SQLite storage.
6. **Is there a separate control plane and data plane?** Conceptually the API coordinates work while training executes in a worker thread. They share one process, so there is no independent data-plane service.
7. **How does the UI obtain records?** It calls the authenticated versioned HTTP endpoints and renders database records. It does not seed fake experiment records.
8. **Why SQLite?** It provides local persistence and transactions with no external setup. It is not a substitute for distributed multi-tenant PostgreSQL infrastructure.
9. **Why Python's standard library?** It keeps the local demo runnable without installed web or ML packages. Production features provided by a mature framework would still need to be added.
10. **What is the strongest honest project summary?** “I built a local lifecycle reference with actual bigram training, evaluation, a release gate, deployment history and rollback, and documented the production gaps.”

## Data and provenance

11. **How is a dataset registered?** A project ID, name, license/provenance string and text are submitted to the dataset endpoint; the server stores them with a generated ID and SHA-256 hash.
12. **How are datasets linked to experiments?** Each training job records the dataset ID; the resulting model records both the job and dataset IDs.
13. **Are dataset records versioned?** New registrations receive new IDs, but there is no formal dataset-version or manifest system. Existing dataset records have no public update endpoint.
14. **How does the hash help?** It lets the worker compare the stored text with the registered digest before training and detect a mismatch.
15. **Does a hash prove trustworthiness?** No. An attacker who changes both the text and its stored hash can bypass this check; signed manifests and access controls would be needed for stronger assurance.
16. **Are train, validation and test splits managed?** No. The operator supplies evaluation text separately; the system does not enforce or verify an independent split.
17. **What is data leakage?** It occurs when evaluation contains information from training or otherwise gives the model an unfair advantage. Independently managed, deduplicated holdouts reduce the risk.
18. **Is PII or secret filtering implemented?** No. Dataset text is stored in plaintext, so only use material suitable for a local development database.
19. **Is license metadata validated?** A nonempty user-supplied string is recorded, but license terms, provenance and permission are not verified.
20. **How would you improve provenance?** Introduce immutable manifests with source, license, partition hashes, processing versions, owners and access policies; verify them at job submission.

## Training and jobs

21. **What does training actually do?** It iterates adjacent characters in the registered text and counts each observed next character for each current character.
22. **What is the learned artifact?** A JSON mapping from each character to counts of observed following characters; its serialized bytes are hashed and stored in SQLite.
23. **What is maximum-likelihood estimation here?** The observed relative frequencies estimate next-character probabilities. Inference uses the most frequent continuation rather than sampling the distribution.
24. **How does inference handle ties?** Candidate characters are sorted before selecting the maximum count, making tie behavior deterministic.
25. **What happens for an unseen context?** Generation stops if the last character has no recorded successor. Evaluation treats an unseen context as incorrect.
26. **What job states are used?** Successful jobs move through QUEUED, VALIDATING, STARTING, RUNNING, CHECKPOINTING and SUCCEEDED; eligible jobs can be cancelled and failures are recorded.
27. **Is EVALUATING part of training?** It appears in the restart cleanup list, but training does not transition into it. Evaluation is a separate model endpoint.
28. **How are transitions protected?** A conditional SQL update requires the expected current state, and the event and update are written in the transaction.
29. **What is an idempotency key?** An optional request header identifies a job submission. Reuse with the same project and dataset returns the existing job; a different request conflicts.
30. **Are retries and checkpoint recovery implemented?** No. On startup, in-flight jobs are marked FAILED and must be resubmitted. There is no durable worker queue or checkpoint recovery.
31. **How does cancellation work?** Eligible jobs can transition to CANCELLED; the worker checks the expected state at transitions. Counting itself is not interrupted immediately.
32. **What happens if the process crashes?** A later startup marks incomplete jobs failed. In-memory threads do not survive the crash and no automatic replay occurs.
33. **Can users submit arbitrary commands?** No. The server invokes a fixed training routine and accepts dataset identifiers, not executable shell commands.
34. **Is training distributed or GPU accelerated?** No. It runs as a thread in the local Python process on the CPU.
35. **What would a durable job system require?** Persistent scheduling, worker leases or heartbeats, idempotent tasks, bounded retries, timeout handling, recovery and resource quotas.

## Evaluation and release

36. **What metric is implemented?** Next-character accuracy: correct predicted next characters divided by all adjacent character pairs in the submitted evaluation text.
37. **How is evaluation independent?** It is a separate request with user-supplied text. The application does not establish that the text is held out; the operator must ensure that.
38. **Does this measure LLM reasoning or safety?** No. It is an illustrative character-level metric, not a general benchmark or safety assessment.
39. **What is the release gate?** The latest stored evaluation must have accuracy at least 0.10, and the stored artifact must match its SHA-256 digest before manual approval.
40. **Why is the threshold not production-ready?** It is arbitrary, covers only one weak metric, and ignores safety, latency, regressions, coverage and uncertainty.
41. **Is approval automatic?** No. An authenticated user must invoke approval after an evaluation meets the example gate. There are no distinct approver roles.
42. **Why not promote based on training loss alone?** Loss on training data may improve while generalization, safety or downstream performance degrades; independent evaluation is necessary.
43. **What are benchmark contamination risks?** Training or tuning on evaluation examples can inflate scores. Use controlled provenance, deduplication and appropriate held-out benchmarks.
44. **Are MMLU, HumanEval or other LLM benchmarks integrated?** No. No external benchmark report is claimed or included.
45. **How would you improve evaluation?** Add versioned held-out datasets, task-specific deterministic metrics, statistically meaningful comparisons, human review and release policies tied to measured risk.
46. **What is a confidence interval?** A range produced by a defined statistical procedure to express sampling uncertainty. A bootstrap interval can resample evaluation examples, but it is not implemented here.
47. **What is pass@k?** An estimate of the probability that at least one of k generated solutions passes a defined test suite. It requires suitable samples and safe execution; neither is implemented here.
48. **What is an LLM judge limitation?** Judges can exhibit position and verbosity biases and may disagree with humans. Randomization, repeated judgments and calibration are potential mitigations, not implemented features.
49. **Why isolate generated code?** Untrusted code can access secrets, consume resources or attack the host. Strong sandboxing and strict limits are prerequisites for executable coding benchmarks.
50. **Is there human-review tooling?** The manual approval action exists, but there is no annotation interface, agreement measurement or human-review export.

## Registry and deployment

51. **What identifies a model?** A generated model ID, with references to its job, project and dataset; the artifact and checksum are stored alongside its state.
52. **Can model artifacts be overwritten through the API?** There is no public artifact update endpoint; approval updates the model's state. Database administrators can still modify stored data directly.
53. **What does deployment mean here?** An active database record maps a project to an approved model. Inference loads the model artifact from SQLite in the same process.
54. **Is this a vLLM deployment?** No. There is no vLLM process, container, GPU serving engine or OpenAI-compatible chat API.
55. **How does rollback work?** The active deployment records the previous model ID. Rollback deactivates the current record and creates a new active record pointing to the previous model.
56. **Why create a new rollback record?** It preserves deployment history rather than silently rewriting the prior record.
57. **What cannot be rolled back here?** Real tokenizer revisions, container images, engine settings and infrastructure are not modeled; the rollback only restores the reference model ID.
58. **Is artifact integrity checked during inference?** Yes. The model's serialized artifact is hashed and compared against its stored checksum before generation.
59. **Does the registry provide model cards?** No. Rich model cards, base-model revisions, tokenizer metadata and adapter metadata remain planned.
60. **How would you design production rollback?** Version and restore the entire deployable bundle: model, tokenizer, serving configuration, image and relevant routing policy, with health checks and audit records.

## API and security

61. **What authentication exists?** Requests to `/api/v1` require a shared bearer token compared using `secrets.compare_digest`. `/health` and the static page are unauthenticated.
62. **Is the token suitable for production?** No. The default token is public, there is no per-user identity or rotation workflow, and TLS and authorization roles are absent.
63. **Is RBAC implemented?** No. Anyone with the shared token can perform the available API actions.
64. **How are request sizes limited?** POST bodies must have a content length between 1 and 1,000,000 bytes. This is not comprehensive denial-of-service protection.
65. **Are requests rate-limited?** No. There are no per-user quotas, bounded request queues or admission controls.
66. **How are errors returned?** The API generally returns JSON error objects and an HTTP status. Some route-level errors omit the request ID, so consistency is incomplete.
67. **Does the API provide OpenAPI documentation?** No. It is implemented with `http.server`, not FastAPI, and no generated OpenAPI specification is provided.
68. **What does the audit log capture?** Selected lifecycle actions, resource identifiers and timestamps. It does not identify distinct users because the system has only one shared token.
69. **Are prompts logged?** The HTTP request logger is disabled; however, registered dataset text and model artifacts are persisted in plaintext.
70. **What is the threat model?** The local reference is exposed to token theft, unauthorized database access, tampering, denial of service and sensitive data leakage. Formal threat modeling and mitigations remain work to do.
71. **Does a checksum provide access control?** No. Integrity verification and authorization solve different problems; an unkeyed checksum does not authenticate who changed an artifact.
72. **How should secrets be managed in production?** Use a dedicated secret manager or platform identity, rotate credentials and restrict access. The local environment variable is a development convenience.
73. **Are tenants isolated?** No. Project IDs provide grouping and some relationship checks, but there is no tenant identity or isolation boundary.
74. **Does the API accept arbitrary code?** No. Its fixed training routine reduces that attack surface, but this alone does not make the server secure.
75. **What should be done before internet exposure?** Replace shared authentication, add authorization and TLS, harden storage and network access, implement admission controls, conduct security review and deploy behind a production server.

## Reliability, operations and testing

76. **How is durability achieved?** SQLite commits persisted records to a local database file. The worker and queue are not independently durable across process failure.
77. **How is failure recovery handled?** On startup unfinished jobs are marked failed; an operator can submit another job. There is no automatic retry or checkpoint resume.
78. **Are transitions auditable?** Transition events and selected audit actions are stored. Failure handling records an event, but audit coverage is not complete.
79. **Are there distributed locks?** No. An in-process lock serializes route operations, and SQLite transactions protect database writes. Multiple server processes are unsupported.
80. **Are database migrations implemented?** No. Tables are created on startup with `CREATE TABLE IF NOT EXISTS`; this is not a schema migration strategy.
81. **How is backup handled?** The README suggests stopping the server and copying the SQLite file. Restoration has not been tested and no automated backup system exists.
82. **Are Prometheus and Grafana integrated?** No. There are no exported metrics, dashboards or distributed tracing.
83. **What production signals would matter?** Request rate, error rate, latency distributions, queue depth, token throughput, GPU memory, job health and cost. These are proposed signals, not measured here.
84. **Are there service-level objectives?** No implemented SLOs or measured error budgets exist. Define them only after agreeing on user-facing availability and latency targets.
85. **Is Docker Compose available?** No. Docker and Kubernetes configurations are not delivered or validated in this repository.
86. **What does the automated test cover?** One integration test exercises authentication, idempotency, two real bigram training jobs, evaluation, approval, deployments, inference and rollback.
87. **What does that test not establish?** It does not establish production performance, security, browser compatibility, GPU behavior, real LLM quality or distributed reliability.
88. **How do you run the test?** From the repository root: `python -m unittest discover -s tests -v`. It uses an isolated temporary SQLite database.
89. **Are load tests or GPU benchmarks available?** No. No performance figures or benchmark outcomes should be claimed from the current code.
90. **How should a production load report be written?** Record workload, hardware, model revision, serving version, request success, latency distributions, token throughput and utilization; report measured results and methodology.

## Design extensions and interview discussion

91. **What is LoRA?** A parameter-efficient adaptation technique that trains low-rank updates to selected model weights. It is not implemented here.
92. **What is QLoRA?** A technique combining quantized base-model weights with trainable low-rank adapters. It requires compatible tooling and hardware and is not implemented here.
93. **What is supervised fine-tuning?** Training a model on example inputs and desired outputs. This repository's bigram count is not an LLM SFT pipeline.
94. **What is DPO?** Direct Preference Optimization trains from preferred and dispreferred responses using a preference-based objective. No DPO integration exists here.
95. **What is PPO in RLHF?** PPO is a reinforcement-learning optimization method often used with a reward model and policy constraints. This project has no PPO pipeline.
96. **What is distillation?** Training a smaller student to reproduce useful behavior of a teacher, typically evaluated on quality, latency and cost. It is planned, not implemented.
97. **What is quantization?** Representing model weights or computations with lower precision to reduce resource needs, potentially affecting accuracy. No quantized LLM serving exists here.
98. **How would you route requests among models?** Start with explicit rules for task, context and latency, then measure quality, cost and routing errors against a baseline; no router is implemented.
99. **How would you plan GPU capacity?** Use representative measured token throughput, workload distributions, memory needs, target utilization and availability. Do not invent benchmark values; no capacity tool exists here.
100. **What would you build next?** Replace the toy training engine with a separately executed small real-model job, introduce durable orchestration and versioned data, and add independent evaluations before attempting production serving. Prioritize by user need and verify each milestone.
