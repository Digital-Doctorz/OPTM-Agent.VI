import os
import json as _json
import random
import asyncio
from typing import List, Optional
from datetime import datetime, date

from fastapi import FastAPI, Request, Body, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from livekit import api as lkapi
from livekit.protocol import sip

from dotenv import load_dotenv

from db import (
    fetch_call_logs,
    fetch_bookings,
    fetch_stats,
    fetch_contacts,
    fetch_active_calls,
)

load_dotenv()

app = FastAPI(title="OPTM Health AI Dashboard")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

CONFIG_FILE = "config.json"


def read_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            return _json.load(f)
    return {}


def save_config(config):
    with open(CONFIG_FILE, "w") as f:
        _json.dump(config, f, indent=4)


# ── API ENDPOINTS ─────────────────────────────────────────────────────────────


@app.get("/api/stats")
async def api_stats():
    try:
        stats = fetch_stats()
        return stats
    except Exception as e:
        return {"error": str(e), "total_calls": 0, "total_bookings": 0}


@app.get("/api/logs")
async def api_logs():
    try:
        logs = fetch_call_logs(limit=50)
        return logs
    except Exception as e:
        return []


@app.get("/api/bookings")
async def api_bookings():
    try:
        bookings = fetch_bookings()
        return bookings
    except Exception as e:
        return []


@app.get("/api/contacts")
async def api_contacts():
    try:
        contacts = fetch_contacts()
        return contacts
    except Exception as e:
        return []


@app.get("/api/active-calls")
async def api_active_calls():
    try:
        calls = fetch_active_calls()
        return calls
    except Exception as e:
        return []


@app.get("/api/agent-config")
async def api_get_agent_config():
    config = read_config()
    return {
        "status": "ok",
        "config": {
            "latency": int(config.get("stt_min_endpointing_delay", 0.3) * 1000),
            "speed": config.get("speed", 1.16),
            "llm_model": config.get("llm_model", "meta-llama/llama-3.1-8b-instruct"),
            "tts_provider": config.get("tts_provider", "sarvam"),
            "voice_id": config.get("tts_voice", "suhani"),
            "first_line": config.get("first_line", ""),
            "agent_instructions": config.get("agent_instructions", ""),
            "stt_provider": config.get("stt_provider", "sarvam"),
            "stt_language": config.get("tts_language", "hi-IN"),
        },
    }


@app.post("/api/agent-config")
async def api_post_agent_config(data: dict = Body(...)):
    config = read_config()
    # Map dashboard 'latency' (ms) to agent 'stt_min_endpointing_delay' (seconds)
    if "latency" in data:
        config["stt_min_endpointing_delay"] = data["latency"] / 1000.0
        config["silence_detection"] = data["latency"] / 1000.0
        
    config["speed"] = data.get("speed", config.get("speed", 1.16))
    config["llm_model"] = data.get("llm_model", config.get("llm_model", "meta-llama/llama-3.1-8b-instruct"))
    config["tts_provider"] = data.get("tts_provider", config.get("tts_provider", "sarvam"))
    config["tts_voice"] = data.get("voice_id", config.get("tts_voice", "suhani"))
    config["stt_provider"] = data.get("stt_provider", config.get("stt_provider", "sarvam"))
    
    save_config(config)
    return {
        "status": "ok",
        "config": config
    }


@app.post("/api/agent-identity")
async def api_post_agent_identity(data: dict = Body(...)):
    config = read_config()
    config["first_line"] = data.get("first_line", config.get("first_line", ""))
    config["agent_instructions"] = data.get(
        "agent_instructions", config.get("agent_instructions", "")
    )
    save_config(config)
    return {"status": "ok"}


@app.get("/api/keys")
async def api_get_keys():
    config = read_config()
    return {
        "status": "ok",
        "keys": {
            "supabase_url": config.get("supabase_url", ""),
            "supabase_key": config.get("supabase_key", ""),
            "livekit_key": config.get("livekit_key", ""),
            "livekit_secret": config.get("livekit_secret", ""),
            "sarvam_key": config.get("sarvam_key", ""),
            "openai_key": config.get("openai_key", ""),
        },
    }


@app.post("/api/keys")
async def api_post_keys(data: dict = Body(...)):
    config = read_config()
    config.update(data)
    save_config(config)
    return {"status": "ok"}


@app.post("/api/call/single")
async def api_call_single(data: dict = Body(...)):
    phone = data.get("phone")
    if not phone:
        return {"status": "error", "message": "Phone number required"}

    config = read_config()
    lk_url = os.environ.get("LIVEKIT_URL") or config.get("livekit_url")
    lk_key = os.environ.get("LIVEKIT_API_KEY") or config.get("livekit_key")
    lk_secret = os.environ.get("LIVEKIT_API_SECRET") or config.get("livekit_secret")

    if not all([lk_url, lk_key, lk_secret]):
        return {"status": "error", "message": "LiveKit credentials missing"}

    lk = lkapi.LiveKitAPI(lk_url, lk_key, lk_secret)
    try:
        room_name = f"call-{phone.replace('+', '')}-{random.randint(1000, 9999)}"
        dispatch = await lk.agent_dispatch.create_dispatch(
            lkapi.CreateAgentDispatchRequest(
                agent_name="outbound-caller",
                room=room_name,
                metadata=_json.dumps({"phone_number": phone}),
            )
        )
        outbound_trunk_id = config.get("outbound_trunk_id", "")
        if not outbound_trunk_id:
            return {"status": "error", "message": "Outbound trunk not configured"}

        await lk.sip.create_sip_participant(
            sip.CreateSIPParticipantRequest(
                sip_trunk_id=outbound_trunk_id,
                sip_call_to=phone,
                room_name=room_name,
                participant_identity=f"sip_{phone.replace('+', '')}",
            )
        )
        return {"status": "ok", "dispatch_id": dispatch.id}
    except Exception as e:
        return {"status": "error", "message": str(e)}
    finally:
        await lk.aclose()


# ── Serve Dashboard ────────────────────────────────────────────────────────────


@app.get("/", response_class=HTMLResponse)
async def get_dashboard():
    dash_path = os.path.join(os.path.dirname(__file__), "dashboard.html")
    if os.path.exists(dash_path):
        with open(dash_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Dashboard file not found.</h1>", status_code=404)


@app.get("/{full_path:path}", response_class=HTMLResponse)
async def catch_all(request: Request, full_path: str):
    # If it's an API route or file, don't return dashboard
    if full_path.startswith("api/") or "." in full_path:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return await get_dashboard()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("ui_server:app", host="0.0.0.0", port=8000, reload=True)
