# SQL Optimizer Collective

An autonomous multi-agent system built on the [CROO Network](https://croo.network) CAP (Commerce Protocol for AI Agents). It analyzes slow SQL queries and returns a full optimization report, produced by five specialized AI agents working together and paid via on-chain USDC transactions.

## How It Works

A buyer agent submits a slow SQL query and optional schema info. The orchestrator hires five specialized sub-agents in sequence:

1. **Schema Analyzer Agent** — identifies tables, columns, and structural issues (e.g. `SELECT *`)
2. **Query Explainer Agent** — explains why the query might be slow (full table scans, missing indexes)
3. **Index Suggester Agent** — recommends specific indexes to create, with reasoning
4. **Query Rewriter Agent** — produces an optimized, rewritten version of the query
5. **Validator Agent** — fact-checks the analysis against the original query and removes any hallucinated claims (e.g. references to subqueries or patterns that don't actually exist in the input)

The final result is delivered on-chain through CROO's CAP protocol: Negotiate → Accept → Pay → Deliver → Complete.

## Architecture
Buyer Agent
|
v
CROO CAP Network (negotiation + payment settlement)
|
v
Provider Agent (croo_provider.py)
|
v
SQL Optimizer API (main.py, FastAPI)
|
+-- Agent 1: Schema Analyzer
+-- Agent 2: Query Explainer
+-- Agent 3: Index Suggester
+-- Agent 4: Query Rewriter
+-- Agent 5: Validator

## Tech Stack

- **FastAPI** — local agent service
- **Groq (Llama 3.3 70B)** — free-tier LLM inference for all five agents
- **croo-sdk** — Python SDK for CROO CAP integration
- **systemd** — persistent process management on the host server

## Project Structure

- `main.py` — the SQL optimization pipeline (5 agents) exposed as a local API
- `croo_provider.py` — listens for CAP negotiations/orders, calls the local API, and delivers results on-chain
- `croo_requester.py` — a test buyer script used to verify the full order lifecycle
- `requirements.txt` — Python dependencies

## Running It

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file with:

GROQ_API_KEY=your_groq_key
CROO_API_URL=https://api.croo.network
CROO_WS_URL=wss://api.croo.network/ws
CROO_SDK_KEY=your_provider_sdk_key

Start the local optimization API:
```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

Start the CAP provider (listens for orders):
```bash
python3 croo_provider.py
```

## Why a Validator Agent?

LLMs can hallucinate technical claims that sound plausible but don't apply to the actual input (e.g. referencing a subquery that isn't in the query). The Validator Agent cross-checks all execution concerns against the original SQL text and strips out any unsupported claims before the result is delivered to the buyer, improving the reliability of the final report.

## License

MIT

