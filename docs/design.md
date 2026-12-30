# Agent flow
```mermaid
flowchart LR
  S((start)) --> C[Calling agent]
  C -- speech --> D[Detail agent + RAG]
  C -- cancel / silent --> X[Decision agent]
  D --> X
  X -- clear --> E((end))
  X -- urgent / unclear --> H[Human interrupt] --> E
```
# Integration design (proposed)
```mermaid
flowchart LR
  B[Booking platform] -- POST /confirmation-runs --> A[Agent API]
  A --> Q[Job queue] --> G[LangGraph workers] --> T[Telephony]
  T -- POST /webhooks/call-status, /webhooks/input --> A
  G --> P[(PostgreSQL)]
  G --> M[(MongoDB)]
  G -- webhook visit.updated --> B
  G --> H[Human dashboard]
```
**APIs:** `POST /confirmation-runs`, `GET /schedule?date=`, `POST /handoffs/{id}/resolve`.
**Tables:** customers, visits, technicians, waiting_list, call_responses, schedule, plus an outbox for webhooks.

| Failure | Handling |
|---|---|
| No answer / busy | Retry with backoff, then human |
| Duplicate telephony webhook | Idempotency key: call id + event |
| Model timeout or bad output | Retry twice, then human |
| Two workers take one slot | DB UNIQUE constraint; try next technician |
| Booking platform down | Outbox retries with backoff, then dead-letter |
| Database down | Pause the queue; place no calls |
