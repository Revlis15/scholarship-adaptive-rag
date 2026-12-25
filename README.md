# ScholarLens

ScholarLens helps students at Hanoi University of Science and Technology (HUST) find international scholarships and exchange programmes, and ask questions about them in Vietnamese. Answers link to the official notices they are based on.

This is the repository of a 2026 graduation thesis. It holds two separate things:

- **The product**: a public web application, final version `v1.0.0-beta.4`.
- **The research**: a controlled comparison of fixed and adaptive retrieval-augmented generation (RAG) pipelines.

They use different models, data and pipelines. Research scores do not describe the product.

**Try it: [scholarlens-web-799956999127.asia-southeast1.run.app](https://scholarlens-web-799956999127.asia-southeast1.run.app)**

The interface is in Vietnamese. The first question after an idle period can take 40 to 55 seconds while the API starts. ScholarLens is an academic prototype, not an official HUST service.

## The problem

Scholarship and exchange calls reach HUST students as scattered web pages and PDF files, from the university and from its partners. Eligibility, benefits, deadlines and required documents sit in different places, and calls from past years look much like current ones. A general chatbot can answer fluently without showing where a deadline came from.

ScholarLens is for students who are looking for a programme or checking the details of one. It searches a fixed set of approved sources, shows the passages behind an answer, and says so when the sources do not settle the question.

## Features

- **Chat** about all indexed sources or one chosen programme, with numbered citations.
- **Source panel** with the quoted passage, publication date and a link to the original notice.
- **Explore** programmes by name, country, level and type.
- **Google sign-in** (optional), which keeps conversation history and saved programmes.
- **Scope checks** that refuse many false premises and unknown programmes before any model is called.

| Explore | Programme page |
|---|---|
| ![List of 30 programmes with search and filters](docs/assets/beta4-explore.png) | ![Programme page with key facts and links into the notices](docs/assets/beta4-programme.png) |

| New chat | Answer with its source, on mobile |
|---|---|
| ![Chat start page with suggested questions](docs/assets/beta4-chat.png) | <img src="docs/assets/beta4-answer-source-mobile.png" alt="An answer about a deadline, with the source passage open" width="300"> |

*Screenshots of the production site, `v1.0.0-beta.4`, taken on 25 December 2026.*

## Architecture

```mermaid
flowchart LR
  U[Browser] --> W["Web: Next.js<br/>public Cloud Run service"]
  W <--> G[Google sign-in]
  W -->|"Cloud Run IAM and a<br/>single-use signed assertion"| A["API: FastAPI<br/>private Cloud Run service"]
  A -->|default| O[OpenAI GPT-6 Luna]
  A -.->|"only if OpenAI is unavailable"| F[Gemini 3.5 Flash-Lite]
  W --> D[("PostgreSQL: accounts,<br/>conversations, quotas")]
  A -->|"replay protection, spending ledger"| D
  A -->|"read-only search"| I[("PostgreSQL and pgvector:<br/>sealed index")]
  S[Owner-signed source list] --> J[Index build job] --> I
```

1. The web service checks the session and quota, then calls the private API.
2. The API checks the scope of the question, embeds it with BGE-M3 and retrieves the 10 nearest passages.
3. Up to 8 passages go to the model in one call. OpenAI spending has a hard daily and total cap.
4. The API accepts only citations that point to passages retrieved for that question.

The search index is built offline from sources approved by the owner, then sealed against changes. The product uses **fixed dense retrieval**: no Adaptive RAG, no reranking and no Qwen3-8B. Details: [architecture as built](docs/product_final/PRODUCT_ARCHITECTURE_AS_BUILT.md) (Vietnamese).

## Technology

| Part | Used |
|---|---|
| Web | Next.js 16, React 19, TypeScript, NextAuth |
| API and ingestion | Python 3.12, FastAPI, Pydantic, pdfplumber |
| Retrieval | `BAAI/bge-m3` embeddings, PostgreSQL 17 with pgvector |
| Generation | OpenAI `gpt-6-luna`, fallback `gemini-3.5-flash-lite` |
| Hosting | Google Cloud Run, Cloud SQL, Cloud Storage, Secret Manager |

## Product data

Snapshot of 24 December 2026:

| | Size |
|---|---|
| Chat index | 92 sources, 453 chunks |
| Explore | 30 programmes, 33 admission rounds, 68 sources |

Chat and Explore are two separately approved sets, so a programme listed in Explore may have documents that Chat does not use. Raw documents are not in this repository. See the [dataset profile](docs/product_final/PRODUCT_DATASET_PROFILE.md).

## Research

> **Status: `PROVISIONAL_NOT_HUMAN_VALIDATED`.** All scores come from two LLM judges. No human audit was carried out.

**Question.** Does reranking only the uncertain queries (Adaptive RAG) give better grounded answers than a fixed pipeline?

**Method.** The study used its own frozen corpus of 105 documents (438 chunks), BGE-M3 retrieval and Qwen3-8B as the generator. Pipelines were chosen on 73 development questions. Three hypotheses were then tested once on 66 held-out questions. The metric, GAS, is the share of required points answered correctly and supported by the retrieved context (0 to 1). Claude Sonnet and GPT-6 Luna scored the answers separately.

| Configuration | GAS, Sonnet / Luna | Reranked | Mean time to prompt (CPU) |
|---|---:|---:|---:|
| C00: dense baseline | 0.423 / 0.380 | 0 % | not measured here |
| G024: best fixed pipeline on development data | 0.419 / 0.380 | 0 % | 0.13 s |
| G024R: always rerank | 0.491 / 0.452 | 100 % | 15.81 s |
| Adaptive: rerank when the top two scores are close | 0.487 / 0.451 | 19.7 % | 3.20 s |

| Hypothesis | Difference in GAS (Sonnet, 95 % CI) | Result |
|---|---|---|
| H1: Adaptive is better than G024 | +0.068 [+0.011, +0.134], Holm-adjusted p = 0.086 | Not established |
| H2: G024 is better than C00 | −0.004 [−0.044, +0.043], Holm-adjusted p = 0.908 | Not established |
| H3: Adaptive is at most 0.05 worse than G024R | −0.003, one-sided lower bound −0.071 | Not established |

**What this means.** The study does not show that Adaptive RAG is better than the fixed pipeline. It also does not show that the two are equivalent. Adaptive reranked far fewer questions than always reranking, but its 95th-percentile time was almost the same (15.95 s and 16.76 s), and it was slower on average than G024.

**Limits.** The held-out set is small, and H1 rests on 9 questions whose scores differed. One reproducibility check failed on the validation split and was accepted before scoring, so the study did not fully follow its original protocol. Times stop at the finished prompt and exclude answer generation.

Read more in the [evaluation report](https://github.com/Revlis15/scholarship-adaptive-rag/blob/40b2ac2736ccb839c692d125c238bc5754217cf2/research/stage_g/FINAL_EVALUATION_REPORT.md) and the [consolidated research package](https://github.com/Revlis15/scholarship-adaptive-rag/tree/df704ef02d5cb926ad626b904b5a75fed8e62c3f/research/final_consolidation) (both Vietnamese). Held-out questions, reference answers and raw judgments are not published.

## Repository structure

| Path | Content |
|---|---|
| [`web/`](web/) | Next.js application, its server routes and tests |
| [`src/sarag/`](src/sarag/) | FastAPI service, ingestion, retrieval and index jobs |
| [`tests/`](tests/), [`fixtures/`](fixtures/) | Python tests and synthetic test documents |
| [`deploy/`](deploy/), [`scripts/`](scripts/) | Release, operations and maintenance scripts |
| [`research/`](research/) | Stage A experiment harness; later stages are on the research branches |
| [`docs/`](docs/) | Guides, decisions and final product documents; `docs/review/` keeps historical records |

| Branch | Content |
|---|---|
| `local/final-uiux-v3-refinement` | Final product (this README) |
| `local/stage-a-remediation-20261211` | Experiment code and reports, Stages A to G |
| `local/final-research-consolidation-20261224` | Final research tables, figures and reports |

## Run locally

**Prerequisites:** Git, Python 3.12, [uv](https://docs.astral.sh/uv/) and Node.js 22. Everything in this section runs on your machine, without a cloud account or API key, and costs nothing. It was tested from a fresh clone on Windows 11 on 25 December 2026; macOS and Linux were not tested.

```sh
git clone --branch local/final-uiux-v3-refinement https://github.com/Revlis15/scholarship-adaptive-rag.git
cd scholarship-adaptive-rag
uv sync --locked --extra gcp
npm --prefix web ci
```

Start the web application, then open <http://127.0.0.1:18372>:

```sh
npm --prefix web run dev -- --hostname 127.0.0.1 --port 18372
```

Explore works in this mode. Chat and sign-in need the services described [below](#configuration-and-data-not-included).

Try the question-answering pipeline on synthetic documents, with stand-ins for the models:

```sh
uv run --no-sync sarag verify-fixtures
uv run --no-sync sarag ask-sandbox "Hồ sơ cần nộp gồm những gì?" --embedder test-hashing --llm test-extractive
```

Start the API on its own; <http://127.0.0.1:18371/readyz> should return `"ready":true`:

```sh
uv run --no-sync python -m uvicorn sarag.app.http:create_app --factory --host 127.0.0.1 --port 18371
```

Run the main tests:

```sh
uv run --no-sync python -m pytest -q
npm --prefix web test
```

Tests that need a PostgreSQL test server are skipped when none is configured. The [development guide](docs/DEVELOPMENT.md) covers builds, browser tests and troubleshooting.

### Configuration and data not included

The complete product cannot be rebuilt from this repository alone. It also needs:

| For | Provide | Main variables |
|---|---|---|
| Google sign-in | Your own OAuth client | `NEXTAUTH_URL`, `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| History, saved programmes, quotas | PostgreSQL, with the web migrations applied | `SARAG_DATABASE_URL` |
| Chat | A model API key. **OpenAI calls are paid** | `CHAT_PROVIDER`, `SARAG_GENERATION_PROVIDER`, `OPENAI_API_KEY`, `GEMINI_API_KEY` |
| Answers with sources | PostgreSQL with pgvector, an index you build and the BGE-M3 weights | `SARAG_RAG_BACKEND`, `SARAG_RAG_DATABASE_URL`, `SARAG_RAG_INDEX_ID` |
| Web-to-API calls | A shared random key | `SARAG_API_URL`, `SARAG_API_ASSERTION_KEY` |

[`.env.example`](.env.example) and [`web/.env.example`](web/.env.example) list the variables for the API and the web application. Put web values in `web/.env.local`, which Git ignores. The API reads its variables from the shell and does not load a `.env` file.

- **Google Cloud credentials** are needed only to deploy or operate the hosted service. Those steps create billable resources; see the [deployment runbook](docs/product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md).
- **Not public:** raw source documents, the signed source list and the built index; the research corpus, held-out questions, reference answers and raw judgments; user data and credentials. The research results therefore cannot be fully reproduced from this repository.

## Known limitations

- Product answers have not been scored against a reference set. The evidence is functional testing and owner acceptance.
- The data is a snapshot. Programme status does not update itself, so always check the official notice before applying.
- Explore does not show verified deadlines. Chat can quote a deadline from a source but does not know today's date.
- Daily quotas apply: 20 questions per account, 30 per guest network address and 50 for all guests together.
- The service runs on minimal infrastructure with no redundancy.

Full list: [known limitations](docs/product_final/PRODUCT_KNOWN_LIMITATIONS.md).

## Documentation and releases

Most documents are in Vietnamese.

| Topic | Document |
|---|---|
| Final release | [Release report](docs/product_final/PRODUCT_FINAL_RELEASE_REPORT.md) |
| Reading the code | [Codebase guide](docs/CODEBASE_GUIDE.md), [system flows](docs/SYSTEM_FLOWS.md) |
| Operations | [Deployment](docs/product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md), [rollback](docs/product_final/PRODUCT_ROLLBACK_RUNBOOK.md), [models and cost](docs/product_final/PRODUCT_LLM_PROVIDER_AND_COST_RUNBOOK.md) |
| Thesis evidence | [Evidence index](docs/product_final/PRODUCT_THESIS_EVIDENCE_INDEX.md) |

| Tag | Change |
|---|---|
| `v1.0.0-beta.4` | Final version: new interface, simplified web code. The API is unchanged from beta.3 |
| `v1.0.0-beta.3` | OpenAI GPT-6 Luna as the default model, with spending caps |
| `v1.0.0-beta.2` | Data refresh to 92 sources |
| `v1.0.0-beta.1` | First public beta |

No open-source licence has been chosen. Scholarship notices belong to their publishers.
