# Voice AI Agent (text simulation)
## Setup
    docker compose up -d
    pip install -r requirements.txt
    cp .env.example .env      # add API keys
    python run.py             # full day: 10 visits + 4 waiting
    python run.py --review    # also resolve human handoffs
    python run.py cases       # 8 test cases -> RESULTS.md
Each run resets the demo data.

## Why two databases
- **PostgreSQL:** customers, visits, technicians, waiting list, responses, schedule. Related data that needs
  constraints and transactions. `UNIQUE(technician_id, visit_date, slot)` prevents double booking.
- **MongoDB:** transcripts, extracted JSON, decision logs. Append-only documents whose shape can change.
  Human cases: `db.decisions.find({sent_to_human: true})`

## Design choices
- Urgent and do-not-call checks are code rules (plus the model's urgent flag).
- Unclear cases go to a person; the agent does not guess.
- Waiting-list customers are called last, and booked only after they confirm.
- RAG uses BM25 because the FAQ is tiny; no embedding service needed.

## LangSmith traces
Successful: `python run.py`. Failed: `$env:MODEL="groq:does-not-exist"; python run.py` (PowerShell).

## Limits
Calls are simulated. Human handoffs are kept in memory (use a Postgres checkpointer in production).
Rescheduling covers other slots tomorrow; other days go to a human.

## Shared traces
- [Successful run](https://aws.smith.langchain.com/public/5b092399-e90f-4745-a187-8fed2dc46a2f/r)
- [Failed run](https://aws.smith.langchain.com/public/fcb8890b-800d-4061-a799-96225f4bd025/r)
