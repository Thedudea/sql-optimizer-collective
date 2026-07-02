"""
SQL Optimizer Collective
An orchestrator agent that hires specialized sub-agents
(schema analyzer, query explainer, index suggester, query rewriter, validator)
to optimize slow SQL queries.
"""

import os
import json
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from groq import Groq
from dotenv import load_dotenv
import sqlparse

load_dotenv()

app = FastAPI(title="SQL Optimizer Collective")

client = Groq(api_key=os.getenv("GROQ_API_KEY"))
MODEL = "llama-3.3-70b-versatile"


class SQLRequest(BaseModel):
    query: str
    schema_info: str = ""


def clean_json_string(text: str) -> str:
    """Removes markdown code fences (```json ... ```) that some LLMs add around JSON output"""
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    return text


def call_groq(system_prompt: str, user_prompt: str) -> str:
    """Helper function to call the Groq model"""
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=1000,
    )
    raw = response.choices[0].message.content
    return clean_json_string(raw)


def dict_to_readable_text(d: dict) -> str:
    """Converts a dict result into a clean, human-readable multi-line string."""
    lines = []
    for key, value in d.items():
        label = key.replace("_", " ").capitalize()
        if isinstance(value, list):
            if not value:
                continue
            lines.append(f"{label}:")
            for item in value:
                if isinstance(item, dict):
                    item_str = ", ".join(f"{k}: {v}" for k, v in item.items())
                    lines.append(f"  - {item_str}")
                else:
                    lines.append(f"  - {item}")
        else:
            lines.append(f"{label}: {value}")
    return "\n".join(lines) if lines else "No issues found."


# ---------- Agent 1: Schema Analyzer ----------
def schema_analyzer_agent(query: str, schema_info: str) -> dict:
    system = """You are a Schema Analyzer Agent. Analyze the SQL query and report:
    - which tables are used
    - which columns appear in WHERE/JOIN/ORDER BY
    - whether the query has structural issues (e.g. SELECT *)
    Return ONLY JSON in this format: {"tables": [], "columns_used": [], "issues": []}"""

    result = call_groq(system, f"Query:\n{query}\n\nSchema Info:\n{schema_info}")
    try:
        return json.loads(result)
    except:
        return {"raw_analysis": result}


# ---------- Agent 2: Query Explainer ----------
def query_explainer_agent(query: str) -> dict:
    system = """You are a Query Explainer Agent. Explain how this SQL query would execute
    and where it might be slow (e.g. full table scan, missing index).
    Only mention concepts that actually apply to the query as written.
    Do not mention subqueries, N+1 patterns, or ORM-related issues unless the query
    literally contains a subquery or is used in a loop context described in the input.
    Return ONLY JSON: {"execution_concerns": [], "estimated_bottlenecks": []}"""

    result = call_groq(system, f"Query:\n{query}")
    try:
        return json.loads(result)
    except:
        return {"raw_explanation": result}


# ---------- Agent 3: Index Suggester ----------
def index_suggester_agent(query: str, schema_analysis: dict) -> dict:
    system = """You are an Index Suggester Agent. Based on the query and schema analysis,
    suggest which indexes should be created.
    Return ONLY JSON: {"suggested_indexes": [{"table": "", "columns": [], "reason": ""}]}"""

    result = call_groq(
        system,
        f"Query:\n{query}\n\nSchema Analysis:\n{json.dumps(schema_analysis)}"
    )
    try:
        return json.loads(result)
    except:
        return {"raw_suggestions": result}


# ---------- Agent 4: Query Rewriter ----------
def query_rewriter_agent(query: str, explanation: dict, indexes: dict) -> dict:
    system = """You are a Query Rewriter Agent. Write an optimized version of the SQL query.
    Avoid SELECT *, remove unnecessary JOINs, optimize the WHERE clause.
    Only describe changes that you actually made to the query text.
    Return ONLY JSON: {"optimized_query": "", "changes_made": []}"""

    result = call_groq(
        system,
        f"Original Query:\n{query}\n\nExecution Concerns:\n{json.dumps(explanation)}\n\nSuggested Indexes:\n{json.dumps(indexes)}"
    )
    try:
        return json.loads(result)
    except:
        return {"raw_rewrite": result}


# ---------- Agent 5: Validator ----------
def validator_agent(query: str, explanation_result: dict) -> dict:
    system = """You are a Validator Agent. Your job is to fact-check execution concerns
    and bottlenecks against the ORIGINAL query only. Remove or correct any claim that
    references something not actually present in the original query (e.g. a subquery,
    an ORM, or a pattern like "N+1" that doesn't apply to a single flat SQL statement).
    Do not invent new issues. Only validate and correct existing ones.
    Return ONLY JSON with this exact structure:
    {"corrected_execution_concerns": [], "corrected_bottlenecks": [], "removed_claims": []}
    "removed_claims" should list any claim you removed and briefly why it was inaccurate."""

    user_prompt = f"""Original Query:
{query}

Execution Concerns to validate:
{json.dumps(explanation_result.get("execution_concerns", []))}

Estimated Bottlenecks to validate:
{json.dumps(explanation_result.get("estimated_bottlenecks", []))}
"""

    result = call_groq(system, user_prompt)
    try:
        return json.loads(result)
    except:
        return {"raw_validation": result}


# ---------- Orchestrator: coordinates all agents ----------
@app.post("/optimize")
def optimize_sql(request: SQLRequest):
    """
    Main endpoint that calls five specialized agents in sequence
    and returns the result formatted to match the CAP deliverable schema:
    schema_analysis, execution_explanation, index_suggestions,
    optimized_query, validation_notes (all as readable strings).
    """
    if not sqlparse.parse(request.query):
        raise HTTPException(status_code=400, detail="Invalid SQL query")

    schema_result = schema_analyzer_agent(request.query, request.schema_info)
    explanation_result = query_explainer_agent(request.query)
    index_result = index_suggester_agent(request.query, schema_result)
    rewrite_result = query_rewriter_agent(request.query, explanation_result, index_result)
    validation_result = validator_agent(request.query, explanation_result)

    if "corrected_execution_concerns" in validation_result:
        explanation_result["execution_concerns"] = validation_result["corrected_execution_concerns"]
    if "corrected_bottlenecks" in validation_result:
        explanation_result["estimated_bottlenecks"] = validation_result["corrected_bottlenecks"]

    optimized_query_text = rewrite_result.get("optimized_query", "")
    changes_made = rewrite_result.get("changes_made", [])
    if changes_made:
        changes_text = "\n".join(f"  - {c}" for c in changes_made)
        optimized_query_full = f"{optimized_query_text}\n\nChanges made:\n{changes_text}"
    else:
        optimized_query_full = optimized_query_text

    removed_claims = validation_result.get("removed_claims", [])
    validation_notes_text = (
        "\n".join(f"- {c}" for c in removed_claims)
        if removed_claims else "No inaccurate claims detected."
    )

    return {
        "schema_analysis": dict_to_readable_text(schema_result),
        "execution_explanation": dict_to_readable_text(explanation_result),
        "index_suggestions": dict_to_readable_text(index_result),
        "optimized_query": optimized_query_full,
        "validation_notes": validation_notes_text,
    }


@app.get("/")
def health_check():
    return {"status": "SQL Optimizer Collective is running"}
