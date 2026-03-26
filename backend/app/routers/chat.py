import json
from collections import Counter, defaultdict
from datetime import datetime
from typing import List, Optional

import anthropic
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import cp_collection, session_collection

router = APIRouter(prefix="/api/chat", tags=["chat"])

_client = None


def get_client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


# ─── Tool Definitions ─────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "get_overview_stats",
        "description": "Return high-level KPIs: total sessions, total energy (kWh), avg session duration, success rate, and active charger count. Optionally filter by date range.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Filter from this date (YYYY-MM-DD)"},
                "end_date": {"type": "string", "description": "Filter up to this date (YYYY-MM-DD)"},
            },
        },
    },
    {
        "name": "get_charger_info",
        "description": "Look up charging point details: location, OEM, model, power rating, connector type. Filter by cp_id, state, city, or program.",
        "input_schema": {
            "type": "object",
            "properties": {
                "cp_id": {"type": "string", "description": "Specific charger ID"},
                "state": {"type": "string", "description": "Filter by state name"},
                "city": {"type": "string", "description": "Filter by city name"},
                "program": {"type": "string", "description": "Filter by charger program"},
                "limit": {"type": "integer", "description": "Max records to return (1-200)", "default": 50},
            },
        },
    },
    {
        "name": "get_energy_trend",
        "description": "Return daily/weekly/monthly energy (kWh) and session counts over a date range. Ideal for time-series analysis.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "End date YYYY-MM-DD"},
                "group_by": {"type": "string", "enum": ["day", "week", "month"], "description": "Grouping granularity"},
                "cp_id": {"type": "string", "description": "Restrict to a single charger"},
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "get_error_analysis",
        "description": "Break down sessions by error code and vendor error code. Shows most frequent errors.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
                "cp_id": {"type": "string", "description": "Restrict to a single charger"},
                "top_n": {"type": "integer", "description": "Top N error codes to return", "default": 15},
            },
        },
    },
    {
        "name": "get_top_chargers",
        "description": "Rank chargers by total_energy (kWh), session_count, or avg_duration (minutes). Returns top N chargers with location details.",
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "enum": ["total_energy", "session_count", "avg_duration"]},
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
                "top_n": {"type": "integer", "description": "Number of chargers to return", "default": 10},
            },
            "required": ["metric"],
        },
    },
    {
        "name": "get_charger_utilization",
        "description": "Sessions per day, total charging hours, avg session duration per charger. Identifies underused or overloaded chargers.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "End date YYYY-MM-DD"},
                "top_n": {"type": "integer", "description": "Return top N chargers by sessions/day", "default": 20},
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "get_connector_type_stats",
        "description": "Compare session metrics across connector types (CCS2, CHAdeMO, Type 2, GB/T, 16A, AC vs DC).",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
            },
        },
    },
    {
        "name": "get_hourly_distribution",
        "description": "How sessions are distributed across hours of the day (0-23). Reveals peak and off-peak charging hours.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
            },
        },
    },
    {
        "name": "get_session_details",
        "description": "Retrieve full details of charging sessions. Filter by cp_id, date range, or stop status.",
        "input_schema": {
            "type": "object",
            "properties": {
                "cp_id": {"type": "string", "description": "Filter by charger ID"},
                "start_date": {"type": "string", "description": "Start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "End date YYYY-MM-DD"},
                "stop_status": {"type": "string", "enum": ["Successful", "Failed / Error", "Incomplete"]},
                "limit": {"type": "integer", "description": "Records to return (1-100)", "default": 20},
            },
        },
    },
    {
        "name": "get_soc_analysis",
        "description": "Battery State-of-Charge (SoC) at session end. Shows distribution and avg SoC by connector type.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
            },
        },
    },
    {
        "name": "get_stop_reason_stats",
        "description": "Why sessions ended: user request, vehicle stop, emergency stop, faults, etc. Frequency breakdown.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
                "cp_id": {"type": "string", "description": "Restrict to a single charger"},
            },
        },
    },
    {
        "name": "get_geographic_stats",
        "description": "Session counts, total energy, and success rates grouped by state or city.",
        "input_schema": {
            "type": "object",
            "properties": {
                "group_by": {"type": "string", "enum": ["state", "city"]},
                "start_date": {"type": "string", "description": "Optional start date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "Optional end date YYYY-MM-DD"},
            },
            "required": ["group_by"],
        },
    },
]


# ─── DB Helpers ───────────────────────────────────────────────────────────────

def _date_query(start_date: Optional[str], end_date: Optional[str]) -> dict:
    q = {}
    if start_date:
        q["$gte"] = start_date
    if end_date:
        q["$lte"] = end_date + " 23:59:59"
    return q


def _get_sessions(start_date=None, end_date=None, cp_id=None, projection=None) -> list:
    if session_collection is None:
        return []
    query = {}
    dq = _date_query(start_date, end_date)
    if dq:
        query["session_start_time"] = dq
    if cp_id:
        query["cp_id"] = cp_id
    proj = {"_id": 0}
    if projection:
        proj.update(projection)
    return list(session_collection.find(query, proj))


def _get_cp_lookup() -> dict:
    if cp_collection is None:
        return {}
    lookup = {}
    for doc in cp_collection.find({}, {
        "_id": 0,
        "Charge Point id": 1, "OEM Name": 1, "Station Alias Name": 1,
        "City": 1, "State": 1, "Connector Standard(AC/DC)": 1, "Power (kW)": 1,
    }):
        cid = str(doc.get("Charge Point id", "")).strip()
        if cid:
            lookup[cid] = {
                "oem": str(doc.get("OEM Name", "Unknown")).strip(),
                "station": str(doc.get("Station Alias Name", "Unknown")).strip(),
                "city": str(doc.get("City", "Unknown")).strip(),
                "state": str(doc.get("State", "Unknown")).strip(),
                "connector_std": str(doc.get("Connector Standard(AC/DC)", "Unknown")).strip(),
                "power_kw": str(doc.get("Power (kW)", "")).strip(),
            }
    return lookup


# ─── Tool Implementations ─────────────────────────────────────────────────────

def tool_get_overview_stats(start_date=None, end_date=None):
    docs = _get_sessions(start_date, end_date, projection={
        "is_Charging": 1, "stop": 1,
        "session_energy_delivered_kwh": 1, "session_duration_minutes": 1, "cp_id": 1,
    })
    if not docs:
        return {"total_sessions": 0, "charging_sessions": 0, "total_energy_kwh": 0,
                "avg_duration_minutes": 0, "success_rate_pct": 0, "active_chargers": 0}

    df = pd.DataFrame(docs)
    df["is_Charging"] = pd.to_numeric(df.get("is_Charging"), errors="coerce").fillna(0)
    df["session_energy_delivered_kwh"] = pd.to_numeric(df.get("session_energy_delivered_kwh"), errors="coerce").fillna(0)
    df["session_duration_minutes"] = pd.to_numeric(df.get("session_duration_minutes"), errors="coerce")

    total = len(df)
    charging = int(df["is_Charging"].sum())
    successful = int(((df["is_Charging"] == 1) & (df["stop"] == "Successful")).sum()) if "stop" in df else 0
    total_energy = round(df["session_energy_delivered_kwh"].sum(), 2)
    avg_dur = round(df["session_duration_minutes"].dropna().mean(), 2) if "session_duration_minutes" in df.columns else 0
    success_rate = round(successful / charging * 100, 2) if charging > 0 else 0
    active_chargers = int(df["cp_id"].nunique()) if "cp_id" in df.columns else 0

    return {
        "total_sessions": total,
        "charging_sessions": charging,
        "total_energy_kwh": total_energy,
        "avg_duration_minutes": float(avg_dur),
        "success_rate_pct": success_rate,
        "active_chargers": active_chargers,
    }


def tool_get_charger_info(cp_id=None, state=None, city=None, program=None, limit=50):
    if cp_collection is None:
        return []
    query = {}
    if cp_id:
        query["Charge Point id"] = cp_id
    if state:
        query["State"] = {"$regex": state, "$options": "i"}
    if city:
        query["City"] = {"$regex": city, "$options": "i"}
    if program:
        query["Program"] = {"$regex": program, "$options": "i"}
    docs = list(cp_collection.find(query, {"_id": 0}).limit(min(int(limit), 200)))
    return [{k: str(v) for k, v in d.items() if v is not None} for d in docs]


def tool_get_energy_trend(start_date, end_date, group_by="day", cp_id=None):
    docs = _get_sessions(start_date, end_date, cp_id, projection={
        "session_start_time": 1, "session_energy_delivered_kwh": 1,
    })
    if not docs:
        return []

    df = pd.DataFrame(docs)
    df["energy"] = pd.to_numeric(df.get("session_energy_delivered_kwh"), errors="coerce").fillna(0)
    df["dt"] = pd.to_datetime(df["session_start_time"].astype(str).str[:10], errors="coerce")
    df = df.dropna(subset=["dt"])

    if group_by == "month":
        df["period"] = df["dt"].dt.to_period("M").astype(str)
    elif group_by == "week":
        df["period"] = df["dt"].dt.to_period("W").astype(str)
    else:
        df["period"] = df["dt"].dt.date.astype(str)

    grouped = (
        df.groupby("period")
        .agg(total_energy_kwh=("energy", lambda x: round(x.sum(), 2)), session_count=("energy", "count"))
        .reset_index()
        .rename(columns={"period": "date"})
        .sort_values("date")
    )
    return grouped.to_dict(orient="records")


def tool_get_error_analysis(start_date=None, end_date=None, cp_id=None, top_n=15):
    docs = _get_sessions(start_date, end_date, cp_id, projection={"vendorErrorCode": 1, "errorCode": 1})
    if not docs:
        return {"vendor_errors": [], "error_codes": []}

    vendor_errors: Counter = Counter()
    error_codes: Counter = Counter()
    skip = {"", "None", "nan", "NoError", "none", "null"}

    for d in docs:
        ve = str(d.get("vendorErrorCode", "")).strip()
        ec = str(d.get("errorCode", "")).strip()
        if ve and ve not in skip:
            vendor_errors[ve] += 1
        if ec and ec not in skip:
            error_codes[ec] += 1

    def fmt(counter: Counter):
        total = sum(counter.values())
        return [{"code": k, "count": v, "pct": round(v / total * 100, 2)} for k, v in counter.most_common(int(top_n))]

    return {"vendor_errors": fmt(vendor_errors), "error_codes": fmt(error_codes)}


def tool_get_top_chargers(metric, start_date=None, end_date=None, top_n=10):
    docs = _get_sessions(start_date, end_date, projection={
        "cp_id": 1, "session_energy_delivered_kwh": 1, "session_duration_minutes": 1, "is_Charging": 1,
    })
    if not docs:
        return []

    cp_lookup = _get_cp_lookup()
    df = pd.DataFrame(docs)
    df["energy"] = pd.to_numeric(df.get("session_energy_delivered_kwh"), errors="coerce").fillna(0)
    df["duration"] = pd.to_numeric(df.get("session_duration_minutes"), errors="coerce").fillna(0)

    result = []
    for cpid, grp in df.groupby("cp_id"):
        info = cp_lookup.get(str(cpid), {})
        result.append({
            "cp_id": str(cpid),
            "oem": info.get("oem", "Unknown"),
            "station": info.get("station", "Unknown"),
            "city": info.get("city", "Unknown"),
            "session_count": len(grp),
            "total_energy_kwh": round(float(grp["energy"].sum()), 2),
            "avg_duration_minutes": round(float(grp["duration"].mean()), 2),
        })

    key_map = {"total_energy": "total_energy_kwh", "session_count": "session_count", "avg_duration": "avg_duration_minutes"}
    result.sort(key=lambda x: x[key_map.get(metric, "session_count")], reverse=True)
    return result[:int(top_n)]


def tool_get_charger_utilization(start_date, end_date, top_n=20):
    docs = _get_sessions(start_date, end_date, projection={
        "cp_id": 1, "session_start_time": 1, "session_duration_minutes": 1,
    })
    if not docs:
        return []

    df = pd.DataFrame(docs)
    df["duration"] = pd.to_numeric(df.get("session_duration_minutes"), errors="coerce").fillna(0)

    try:
        d1 = datetime.strptime(start_date, "%Y-%m-%d")
        d2 = datetime.strptime(end_date, "%Y-%m-%d")
        days = max((d2 - d1).days + 1, 1)
    except Exception:
        days = 1

    result = []
    for cpid, grp in df.groupby("cp_id"):
        sessions = len(grp)
        result.append({
            "cp_id": str(cpid),
            "sessions_per_day": round(sessions / days, 2),
            "total_sessions": sessions,
            "total_charging_hours": round(float(grp["duration"].sum()) / 60, 2),
            "avg_duration_minutes": round(float(grp["duration"].mean()), 2),
        })

    result.sort(key=lambda x: x["sessions_per_day"], reverse=True)
    return result[:int(top_n)]


def tool_get_connector_type_stats(start_date=None, end_date=None):
    docs = _get_sessions(start_date, end_date, projection={
        "cp_id": 1, "session_energy_delivered_kwh": 1,
        "session_duration_minutes": 1, "stop": 1, "is_Charging": 1,
    })
    if not docs:
        return []

    cp_lookup = _get_cp_lookup()
    df = pd.DataFrame(docs)
    df["energy"] = pd.to_numeric(df.get("session_energy_delivered_kwh"), errors="coerce").fillna(0)
    df["duration"] = pd.to_numeric(df.get("session_duration_minutes"), errors="coerce").fillna(0)
    df["is_Charging"] = pd.to_numeric(df.get("is_Charging"), errors="coerce").fillna(0)
    df["connector_std"] = df["cp_id"].apply(lambda x: cp_lookup.get(str(x), {}).get("connector_std", "Unknown"))

    result = []
    for ctype, grp in df.groupby("connector_std"):
        charging = int(grp["is_Charging"].sum())
        successful = int(((grp["is_Charging"] == 1) & (grp["stop"] == "Successful")).sum()) if "stop" in grp.columns else 0
        result.append({
            "connector_type": str(ctype),
            "session_count": len(grp),
            "avg_energy_kwh": round(float(grp["energy"].mean()), 2),
            "avg_duration_minutes": round(float(grp["duration"].mean()), 2),
            "success_rate_pct": round(successful / charging * 100, 2) if charging > 0 else 0,
        })

    result.sort(key=lambda x: x["session_count"], reverse=True)
    return result


def tool_get_hourly_distribution(start_date=None, end_date=None):
    docs = _get_sessions(start_date, end_date, projection={"session_start_time": 1})
    if not docs:
        return []

    hours: Counter = Counter()
    for d in docs:
        t = str(d.get("session_start_time", ""))
        try:
            hours[int(t[11:13])] += 1
        except Exception:
            pass

    total = sum(hours.values())
    return [
        {"hour": h, "session_count": hours.get(h, 0), "pct": round(hours.get(h, 0) / total * 100, 2) if total else 0}
        for h in range(24)
    ]


def tool_get_session_details(cp_id=None, start_date=None, end_date=None, stop_status=None, limit=20):
    if session_collection is None:
        return []
    query = {}
    dq = _date_query(start_date, end_date)
    if dq:
        query["session_start_time"] = dq
    if cp_id:
        query["cp_id"] = cp_id
    if stop_status:
        query["stop"] = stop_status
    docs = list(session_collection.find(query, {"_id": 0}).limit(min(int(limit), 100)))
    return [{k: str(v) for k, v in d.items()} for d in docs]


def tool_get_soc_analysis(start_date=None, end_date=None):
    docs = _get_sessions(start_date, end_date, projection={"cp_id": 1, "SoC": 1, "soc_stop": 1})
    if not docs:
        return {"total_with_soc": 0, "avg_soc": 0, "distribution": [], "avg_by_connector": []}

    cp_lookup = _get_cp_lookup()
    soc_vals = []
    connector_soc: defaultdict = defaultdict(list)

    for d in docs:
        raw = d.get("SoC") or d.get("soc_stop")
        try:
            val = float(str(raw).replace("%", ""))
            if 0 <= val <= 100:
                soc_vals.append(val)
                ctype = cp_lookup.get(str(d.get("cp_id", "")), {}).get("connector_std", "Unknown")
                connector_soc[ctype].append(val)
        except Exception:
            pass

    buckets = {"0-20%": 0, "21-40%": 0, "41-60%": 0, "61-80%": 0, "81-100%": 0}
    for v in soc_vals:
        if v <= 20:
            buckets["0-20%"] += 1
        elif v <= 40:
            buckets["21-40%"] += 1
        elif v <= 60:
            buckets["41-60%"] += 1
        elif v <= 80:
            buckets["61-80%"] += 1
        else:
            buckets["81-100%"] += 1

    total = len(soc_vals)
    return {
        "total_with_soc": total,
        "avg_soc": round(sum(soc_vals) / total, 2) if total else 0,
        "distribution": [{"range": k, "count": v, "pct": round(v / total * 100, 2) if total else 0} for k, v in buckets.items()],
        "avg_by_connector": [{"connector_type": k, "avg_soc": round(sum(v) / len(v), 2)} for k, v in connector_soc.items() if v],
    }


def tool_get_stop_reason_stats(start_date=None, end_date=None, cp_id=None):
    docs = _get_sessions(start_date, end_date, cp_id, projection={"stop": 1, "StopReason": 1})
    if not docs:
        return []

    reasons: Counter = Counter()
    for d in docs:
        r = d.get("StopReason") or d.get("stop")
        if r:
            reasons[str(r).strip()] += 1

    total = sum(reasons.values())
    return [{"reason": k, "count": v, "pct": round(v / total * 100, 2)} for k, v in reasons.most_common()]


def tool_get_geographic_stats(group_by, start_date=None, end_date=None):
    docs = _get_sessions(start_date, end_date, projection={
        "cp_id": 1, "session_energy_delivered_kwh": 1, "stop": 1, "is_Charging": 1,
    })
    if not docs:
        return []

    cp_lookup = _get_cp_lookup()
    df = pd.DataFrame(docs)
    df["energy"] = pd.to_numeric(df.get("session_energy_delivered_kwh"), errors="coerce").fillna(0)
    df["is_Charging"] = pd.to_numeric(df.get("is_Charging"), errors="coerce").fillna(0)
    df["location"] = df["cp_id"].apply(lambda x: cp_lookup.get(str(x), {}).get(group_by, "Unknown"))

    result = []
    for loc, grp in df.groupby("location"):
        charging = int(grp["is_Charging"].sum())
        successful = int(((grp["is_Charging"] == 1) & (grp["stop"] == "Successful")).sum()) if "stop" in grp.columns else 0
        result.append({
            group_by: str(loc),
            "total_sessions": len(grp),
            "total_energy_kwh": round(float(grp["energy"].sum()), 2),
            "success_rate_pct": round(successful / charging * 100, 2) if charging > 0 else 0,
        })

    result.sort(key=lambda x: x["total_sessions"], reverse=True)
    return result


# ─── Tool Dispatcher ──────────────────────────────────────────────────────────

def execute_tool(name: str, inp: dict):
    try:
        dispatch = {
            "get_overview_stats": tool_get_overview_stats,
            "get_charger_info": tool_get_charger_info,
            "get_energy_trend": tool_get_energy_trend,
            "get_error_analysis": tool_get_error_analysis,
            "get_top_chargers": tool_get_top_chargers,
            "get_charger_utilization": tool_get_charger_utilization,
            "get_connector_type_stats": tool_get_connector_type_stats,
            "get_hourly_distribution": tool_get_hourly_distribution,
            "get_session_details": tool_get_session_details,
            "get_soc_analysis": tool_get_soc_analysis,
            "get_stop_reason_stats": tool_get_stop_reason_stats,
            "get_geographic_stats": tool_get_geographic_stats,
        }
        fn = dispatch.get(name)
        if not fn:
            return {"error": f"Unknown tool: {name}"}
        return fn(**inp)
    except Exception as e:
        return {"error": str(e)}


# ─── Request/Response Schemas ─────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []


# ─── System Prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = f"""You are Zeon AI, an AI analyst for the Zeon EV charging network in India.
You have access to real-time data tools to answer questions about charging sessions, energy trends, charger performance, errors, utilisation, geography, and more.

Guidelines:
- Always call the appropriate tool to fetch real data before answering — never make up numbers
- Be concise, clear, and data-driven in your responses
- Format numbers clearly (e.g., "1,234 sessions", "456.78 kWh", "92.3% success rate")
- When the user asks about a time period, pass it through to the tool
- If multiple tools are needed, call them in sequence
- Today's date is {datetime.utcnow().strftime("%Y-%m-%d")}
"""


# ─── Chat Endpoint ────────────────────────────────────────────────────────────

@router.post("")
async def chat(req: ChatRequest):
    if session_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    messages = [{"role": m.role, "content": m.content} for m in req.history]
    messages.append({"role": "user", "content": req.message})

    client = get_client()

    try:
        for _ in range(10):  # max agentic iterations
            response = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=messages,
            )

            if response.stop_reason == "end_turn":
                text = "".join(block.text for block in response.content if hasattr(block, "text"))
                return {"response": text}

            if response.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": response.content})
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        result = execute_tool(block.name, block.input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result, default=str),
                        })
                messages.append({"role": "user", "content": tool_results})
            else:
                break

    except anthropic.RateLimitError:
        return {"response": "Rate limit reached. Please wait a moment and try again."}
    except anthropic.AuthenticationError:
        return {"response": "API key is invalid or not configured. Please check ANTHROPIC_API_KEY in .env."}
    except Exception as e:
        return {"response": f"Error: {str(e)}"}

    return {"response": "I couldn't complete the analysis. Please try again."}
