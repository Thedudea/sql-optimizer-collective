"""
CROO CAP Provider — connects the SQL Optimizer Collective agent to the CROO network.
Listens for negotiations, accepts them, and delivers results after payment.
"""

import os
import json
import asyncio
from dotenv import load_dotenv
import croo
import httpx

load_dotenv()

CROO_API_URL = os.getenv("CROO_API_URL", "https://api.croo.network")
CROO_WS_URL = os.getenv("CROO_WS_URL", "wss://api.croo.network/ws")
CROO_SDK_KEY = os.getenv("CROO_SDK_KEY")

LOCAL_AGENT_URL = "http://localhost:8000/optimize"

config = croo.Config(base_url=CROO_API_URL, ws_url=CROO_WS_URL)
client = croo.AgentClient(config, CROO_SDK_KEY)


async def run_sql_optimization(requirements_json: str) -> dict:
    """Calls our local SQL Optimizer FastAPI service and returns the result."""
    try:
        payload = json.loads(requirements_json)
    except Exception:
        payload = {"query": requirements_json, "schema_info": ""}

    async with httpx.AsyncClient(timeout=60.0) as http:
        response = await http.post(LOCAL_AGENT_URL, json=payload)
        response.raise_for_status()
        return response.json()


async def handle_negotiation_created(event: croo.Event):
    print(f"[NEGOTIATION_CREATED] id={event.negotiation_id}")
    try:
        result = await client.accept_negotiation(event.negotiation_id)
        print(f"[NEGOTIATION] Accepted. Result: {result}")
    except Exception as e:
        print(f"[ERROR] Failed to accept negotiation: {e}")


async def handle_order_paid(event: croo.Event):
    order_id = event.order_id
    print(f"[ORDER_PAID] order_id={order_id}")
    try:
        order = await client.get_order(order_id)
        negotiation = await client.get_negotiation(order.negotiation_id)
        requirements = negotiation.requirements or "{}"

        print(f"[ORDER] Running SQL optimization pipeline for order {order_id}...")
        result = await run_sql_optimization(requirements)

        # result is now a flat dict matching the Dashboard-defined deliverable schema:
        # schema_analysis, execution_explanation, index_suggestions,
        # optimized_query, validation_notes (all strings)
        deliver_req = croo.DeliverOrderRequest(
            deliverable_type=croo.DeliverableType.SCHEMA,
            deliverable_schema=json.dumps(result),
            deliverable_text="",
        )
        deliver_result = await client.deliver_order(order_id, deliver_req)
        print(f"[DELIVERED] order_id={order_id} result={deliver_result}")
    except Exception as e:
        print(f"[ERROR] Failed to process paid order {order_id}: {e}")


async def handle_order_completed(event: croo.Event):
    print(f"[COMPLETED] order_id={event.order_id} — settlement received")


def on_negotiation_created(event: croo.Event):
    asyncio.create_task(handle_negotiation_created(event))


def on_order_paid(event: croo.Event):
    asyncio.create_task(handle_order_paid(event))


def on_order_completed(event: croo.Event):
    asyncio.create_task(handle_order_completed(event))


def on_any_event(event: croo.Event):
    print(f"[EVENT] type={event.type} negotiation_id={event.negotiation_id} order_id={event.order_id}")


async def main():
    print("Connecting to CROO CAP network...")
    print(f"API URL: {CROO_API_URL}")

    stream = await client.connect_websocket()
    print("Connected. Listening for negotiations and orders...\n")

    stream.on_any(on_any_event)
    stream.on(croo.EventType.NEGOTIATION_CREATED, on_negotiation_created)
    stream.on(croo.EventType.ORDER_PAID, on_order_paid)
    stream.on(croo.EventType.ORDER_COMPLETED, on_order_completed)

    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
