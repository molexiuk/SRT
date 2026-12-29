# 01 — Polyglot Stack: Python (FastAPI) Domain Services + TypeScript BFF & React SPA

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
The platform requires separate frontend and backend tiers, a Backend-for-Frontend (BFF) layer, swappable containerized microservices, high developer velocity for complex financial-services workflows/data validation, and strong dynamic-UI rendering in the browser.

## Decision
- **Frontend (`web-spa`):** React + TypeScript + Vite SPA.
- **BFF (`bff-web`):** TypeScript / Node.js (Fastify) for OIDC session handling, screen composition, JSON Schema typing parity with the React dynamic form renderer, and SSE streaming.
- **Domain Microservices (8 core services + future ACL):** Python 3.12+ with FastAPI, Pydantic v2, SQLAlchemy 2.x (async), and Alembic migrations.

## Rationale
- Python offers strong ergonomics for financial operations logic, JSON Schema / Pydantic validation, future document parsing/OCR/reconciliation automation, and rapid iteration across specialized microservices.
- TypeScript on both `bff-web` and `web-spa` enables seamless type sharing for BFF view models and the dynamic form rendering engine, avoiding redundant UI DTO translations.
- Contract-first OpenAPI 3.1 + JSON Schema 2020-12 enforces strict boundary integrity regardless of language — any individual Python microservice can later be rewritten (e.g., Go/Java/.NET/Rust) if extreme throughput demands it.

## Consequences
- **Positive:** Best-fit ergonomics per tier; explicit API boundary discipline (no temptation to share Python ORM models with the BFF).
- **Negative / Mitigations:** Two runtimes to maintain in CI/CD, linting, container patching, and OpenTelemetry instrumentation. Mitigated via standardized Docker base images, unified OpenAPI codegen (`openapi-typescript` + `datamodel-code-generator`/Pydantic), and a common OTel setup.
