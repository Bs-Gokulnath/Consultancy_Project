import ast
import json
from typing import Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from app.db import cp_collection, session_collection
from app.processing.ocpp_processor import json_safe, build_summary

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


# ─── Filter Options ──────────────────────────────────────────────────────────

@router.get("/filter-options")
async def filter_options():
    """Return all available stations, OEMs, and CPIDs from the CP details collection."""
    if cp_collection is None:
        return JSONResponse(content={"stations": [], "oems": [], "cpids": []})

    try:
        docs = list(cp_collection.find({}, {
            "_id": 0,
            "Charge Point id": 1,
            "OEM Name": 1,
            "Station Alias Name": 1,
            "Connector Standard(AC/DC)": 1,
            "Power (kW)": 1,
        }))

        stations = sorted({str(d.get("Station Alias Name", "")).strip() for d in docs if d.get("Station Alias Name")})
        oems = sorted({str(d.get("OEM Name", "")).strip() for d in docs if d.get("OEM Name")})
        cpids = []
        for d in docs:
            cid = d.get("Charge Point id")
            if cid:
                cpids.append({
                    "cpid": str(cid).strip(),
                    "oem": str(d.get("OEM Name", "Unknown")).strip(),
                    "capacity": str(d.get("Power (kW)", "")).strip(),
                })
        cpids_sorted = sorted(cpids, key=lambda x: x["cpid"])

        return JSONResponse(content={"stations": stations, "oems": oems, "cpids": cpids_sorted})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching filter options: {str(e)}")


# ─── Session Report ───────────────────────────────────────────────────────────

@router.get("/session-report")
async def session_report(
    start_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD)"),
    cp_id: Optional[str] = Query(None, description="CP ID"),
    s_n: Optional[str] = Query(None, description="Station Alias Name (partial match)"),
    oem: Optional[str] = Query(None, description="OEM Name (partial match)"),
):
    if session_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB not connected")

    query = {}
    if start_date or end_date:
        query["session_start_time"] = {}
        if start_date:
            query["session_start_time"]["$gte"] = start_date
        if end_date:
            query["session_start_time"]["$lte"] = end_date + " 23:59:59"

    if (s_n or oem) and cp_collection is not None:
        cp_filter = {}
        if s_n:
            cp_filter["Station Alias Name"] = {"$regex": s_n, "$options": "i"}
        if oem:
            cp_filter["OEM Name"] = {"$regex": oem, "$options": "i"}
        matched = cp_collection.distinct("Charge Point id", cp_filter)
        if not matched:
            return JSONResponse(content={"total_sessions": 0, "cp_ids": [], **{f"report_connector{c}": {} for c in range(1, 7)}})
        if cp_id:
            matched = [c for c in matched if c == cp_id]
        query["cp_id"] = {"$in": matched}
    elif cp_id:
        query["cp_id"] = cp_id

    docs = list(session_collection.find(query, {"_id": 0}))
    if not docs:
        return JSONResponse(content={"total_sessions": 0, "cp_ids": [], **{f"report_connector{c}": {} for c in range(1, 7)}})

    df = pd.DataFrame(docs)

    if "all_errors" in df.columns:
        def _parse_errors(val):
            if isinstance(val, list):
                return val
            try:
                return ast.literal_eval(str(val))
            except Exception:
                return []
        df["all_errors"] = df["all_errors"].apply(_parse_errors)

    numeric_cols = [
        "is_Preparing", "is_Auto_Start", "is_REMOTE_Start", "is_RFID_Start",
        "is_Charging", "session_energy_delivered_kwh", "session_duration_minutes",
        "Power.Active.Import", "session_peak_power_kw",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    cp_ids = sorted(df["cp_id"].dropna().unique().tolist()) if "cp_id" in df.columns else []

    connector_reports = {}
    for c in range(1, 7):
        sub = df[df["connector_id"].astype(str) == str(c)].copy()
        connector_reports[c] = json_safe(build_summary(sub))

    return JSONResponse(content={
        "start_date": start_date,
        "end_date": end_date,
        "cp_ids": cp_ids,
        "total_sessions": len(docs),
        **{f"report_connector{c}": connector_reports[c] for c in range(1, 7)},
    })


# ─── Dashboard ────────────────────────────────────────────────────────────────

def _empty_dashboard_response():
    empty = {
        "totalSessions": 0, "chargingSessions": 0, "positiveSessions": 0, "negativeSessions": 0,
        "prechargingFailures": 0, "networkPerformance": 0.0,
        "totalEnergy": 0.0, "avgSessionDuration": 0.0, "peakPower": 0.0,
    }
    return {
        "filterOptions": {"oems": [], "stations": [], "cpids": []},
        "metrics": {"combined": empty, **{f"connector{c}": empty for c in range(0, 7)}},
        "sessionTrend": [],
        "networkPerformance": {"byOEM": [], "byStation": []},
        "prechargingFailures": {"byOEM": [], "byStation": []},
        "errorBreakdown": [],
        "authMethods": [],
        "chargingShare": [],
    }


@router.get("/dashboard")
async def dashboard(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    cp_id: Optional[str] = Query(None),
    s_n: Optional[str] = Query(None),
    oem: Optional[str] = Query(None),
    connector_type: Optional[str] = Query(None),
):
    if session_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB not connected")

    # Build CP lookup
    cp_lookup = {}
    if cp_collection is not None:
        for doc in cp_collection.find({}, {"_id": 0, "Charge Point id": 1, "OEM Name": 1, "Station Alias Name": 1, "Connector Standard(AC/DC)": 1}):
            cid = doc.get("Charge Point id")
            if cid is not None:
                cp_lookup[str(cid).strip()] = {
                    "oem_name": doc.get("OEM Name", "Unknown"),
                    "station_name": doc.get("Station Alias Name", "Unknown"),
                    "connector_std": doc.get("Connector Standard(AC/DC)", "Unknown"),
                }

    # Build query
    query = {}
    if start_date or end_date:
        query["session_start_time"] = {}
        if start_date:
            query["session_start_time"]["$gte"] = start_date
        if end_date:
            query["session_start_time"]["$lte"] = end_date + " 23:59:59"

    if cp_id:
        query["cp_id"] = cp_id

    if (s_n or oem) and cp_collection is not None:
        cp_filter = {}
        if s_n:
            cp_filter["Station Alias Name"] = {"$regex": s_n, "$options": "i"}
        if oem:
            cp_filter["OEM Name"] = {"$regex": oem, "$options": "i"}
        matched = cp_collection.distinct("Charge Point id", cp_filter)
        if not matched:
            return JSONResponse(content=_empty_dashboard_response())
        if cp_id:
            matched = [c for c in matched if c == cp_id]
        query["cp_id"] = {"$in": matched}

    docs = list(session_collection.find(query, {"_id": 0}))
    if not docs:
        return JSONResponse(content=_empty_dashboard_response())

    df = pd.DataFrame(docs)

    for col in ["is_Charging", "is_Preparing", "is_Auto_Start", "is_REMOTE_Start", "is_RFID_Start",
                "session_energy_delivered_kwh", "session_peak_power_kw", "Power.Active.Import",
                "session_duration_minutes"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    def _lookup(cpid_val, field):
        if pd.isna(cpid_val):
            return "Unknown"
        return cp_lookup.get(str(cpid_val).strip(), {}).get(field, "Unknown")

    if "cp_id" in df.columns:
        df["oem_name"] = df["cp_id"].apply(lambda x: _lookup(x, "oem_name"))
        df["station_name"] = df["cp_id"].apply(lambda x: _lookup(x, "station_name"))
        df["connector_std"] = df["cp_id"].apply(lambda x: _lookup(x, "connector_std"))
    else:
        df["oem_name"] = "Unknown"
        df["station_name"] = "Unknown"
        df["connector_std"] = "Unknown"

    if connector_type and connector_type.upper() not in ("COMBINED", "ALL"):
        ct = connector_type.upper()
        df = df[df["connector_std"].str.upper().str.contains(ct, na=False)]

    if df.empty:
        return JSONResponse(content=_empty_dashboard_response())

    def _is_negative(row):
        if row.get("is_Charging", 0) != 1:
            return 0
        return 0 if row.get("stop") == "Successful" else 1

    df["is_negative"] = df.apply(_is_negative, axis=1).astype(int)
    df["is_precharging_fail"] = ((df["is_Preparing"].fillna(0) == 1) & (df["is_Charging"].fillna(0) == 0)).astype(int)
    df["is_charging_fail"] = ((df["is_Charging"].fillna(0) == 1) & (df["stop"] == "Failed / Error")).astype(int)
    df["is_incomplete"] = (df["stop"] == "Incomplete").astype(int)

    filter_options = {
        "oems": sorted(df["oem_name"].dropna().unique().tolist()),
        "stations": sorted(df["station_name"].dropna().unique().tolist()),
        "cpids": sorted(df["cp_id"].dropna().unique().tolist()) if "cp_id" in df.columns else [],
    }

    def _metrics(sub):
        total = len(sub)
        if total == 0:
            return {"totalSessions": 0, "chargingSessions": 0, "positiveSessions": 0, "negativeSessions": 0,
                    "prechargingFailures": 0, "networkPerformance": 0.0, "totalEnergy": 0.0, "avgSessionDuration": 0.0, "peakPower": 0.0}
        charging = int(sub["is_Charging"].fillna(0).sum())
        positive = int(((sub["is_Charging"].fillna(0) == 1) & (sub["stop"] == "Successful")).sum())
        negative = int(sub["is_negative"].sum())
        precharging = int(sub["is_precharging_fail"].sum())
        total_energy = round(pd.to_numeric(sub.get("session_energy_delivered_kwh", pd.Series()), errors="coerce").sum(), 2) if "session_energy_delivered_kwh" in sub.columns else 0.0
        avg_dur = 0.0
        if "session_duration_minutes" in sub.columns:
            vals = pd.to_numeric(sub["session_duration_minutes"], errors="coerce").dropna()
            if not vals.empty:
                avg_dur = round(vals.mean(), 2)
        peak = 0.0
        if "session_peak_power_kw" in sub.columns:
            vals = pd.to_numeric(sub["session_peak_power_kw"], errors="coerce").dropna()
            if not vals.empty:
                peak = round(vals.max(), 2)
        net_perf = round(positive / charging * 100, 2) if charging > 0 else 0.0
        return {"totalSessions": total, "chargingSessions": charging, "positiveSessions": positive, "negativeSessions": negative,
                "prechargingFailures": precharging, "networkPerformance": net_perf, "totalEnergy": total_energy,
                "avgSessionDuration": avg_dur, "peakPower": peak}

    combined_df = df[df["connector_id"].astype(str).str.strip() != "0"] if "connector_id" in df.columns else df
    metrics = {"combined": _metrics(combined_df)}
    for c in range(0, 7):
        sub = df[df["connector_id"].astype(str) == str(c)] if "connector_id" in df.columns else pd.DataFrame()
        metrics[f"connector{c}"] = _metrics(sub)

    # Session trend
    session_trend = []
    if "session_start_time" in df.columns:
        df["_date"] = df["session_start_time"].astype(str).str[:10]
        trend = (
            df.groupby("_date")
            .agg(peakPower=("session_peak_power_kw", lambda x: round(pd.to_numeric(x, errors="coerce").max() or 0, 2)),
                 avgPower=("session_peak_power_kw", lambda x: round(pd.to_numeric(x, errors="coerce").mean() or 0, 2)),
                 totalSessions=("is_negative", "count"))
            .reset_index().rename(columns={"_date": "date"}).sort_values("date")
        )
        session_trend = json_safe(trend.to_dict(orient="records"))

    # Network performance by OEM/station
    def _neg_by_group(group_col, field_name):
        rows = []
        if group_col not in df.columns:
            return rows
        for name, grp in df.groupby(group_col):
            charging = int(grp["is_Charging"].fillna(0).sum())
            neg = int(grp["is_negative"].sum())
            neg_pct = round(neg / charging * 100, 2) if charging > 0 else 0
            rows.append({field_name: str(name), "totalSessions": charging, "negativeStops": neg, "negativeStopPercentage": neg_pct})
        rows.sort(key=lambda x: x["negativeStopPercentage"], reverse=True)
        return rows

    network_performance = {"byOEM": _neg_by_group("oem_name", "oem"), "byStation": _neg_by_group("station_name", "station")}

    def _pre_by_group(group_col, field_name):
        rows = []
        if group_col not in df.columns:
            return rows
        pf = df[df["is_precharging_fail"] == 1]
        for name, grp in pf.groupby(group_col):
            rows.append({field_name: str(name), "count": len(grp)})
        rows.sort(key=lambda x: x["count"], reverse=True)
        return rows

    precharging_failures = {"byOEM": _pre_by_group("oem_name", "oem"), "byStation": _pre_by_group("station_name", "station")}

    # Error breakdown
    error_breakdown = []
    if "vendorErrorCode" in df.columns:
        err = df["vendorErrorCode"].dropna().astype(str)
        err = err[~err.isin(["", "None", "nan", "NoError", "Precharging Failure"])]
        if not err.empty:
            counts = err.value_counts()
            total_err = int(counts.sum())
            for code, cnt in counts.head(10).items():
                error_breakdown.append({"errorCode": code, "count": int(cnt), "percentage": round(int(cnt) / total_err * 100, 2)})

    # Auth methods
    auth_methods = []
    for method, col in [("Auto", "is_Auto_Start"), ("Remote", "is_REMOTE_Start"), ("RFID", "is_RFID_Start")]:
        cnt = int(df[col].fillna(0).sum()) if col in df.columns else 0
        if cnt > 0:
            auth_methods.append({"method": method, "value": cnt})

    # Charging share by OEM
    charging_share = []
    if "oem_name" in df.columns:
        total_all = len(df)
        for name, grp in df.groupby("oem_name"):
            cnt = len(grp)
            charging_share.append({"oem": str(name), "value": cnt, "percentage": round(cnt / total_all * 100, 2) if total_all > 0 else 0})
        charging_share.sort(key=lambda x: x["value"], reverse=True)

    return JSONResponse(content=json_safe({
        "filterOptions": filter_options,
        "metrics": metrics,
        "sessionTrend": session_trend,
        "networkPerformance": network_performance,
        "prechargingFailures": precharging_failures,
        "errorBreakdown": error_breakdown,
        "authMethods": auth_methods,
        "chargingShare": charging_share,
    }))


# ─── CPID Rankings ────────────────────────────────────────────────────────────

@router.get("/dashboard/cpid-rankings")
async def cpid_rankings(
    oem: Optional[str] = Query(None),
    station: Optional[str] = Query(None),
    connector_type: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
):
    if session_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB not connected")

    cp_lookup = {}
    if cp_collection is not None:
        for doc in cp_collection.find({}, {"_id": 0, "Charge Point id": 1, "OEM Name": 1, "Station Alias Name": 1, "Connector Standard(AC/DC)": 1}):
            cid = str(doc.get("Charge Point id", ""))
            cp_lookup[cid] = {
                "oem_name": doc.get("OEM Name", "Unknown"),
                "connector_std": doc.get("Connector Standard(AC/DC)", "Unknown"),
            }

    query = {}
    if start_date or end_date:
        query["session_start_time"] = {}
        if start_date:
            query["session_start_time"]["$gte"] = start_date
        if end_date:
            query["session_start_time"]["$lte"] = end_date + " 23:59:59"

    if (oem or station) and cp_collection is not None:
        cp_filter = {}
        if oem:
            cp_filter["OEM Name"] = {"$regex": oem, "$options": "i"}
        if station:
            cp_filter["Station Alias Name"] = {"$regex": station, "$options": "i"}
        matched = cp_collection.distinct("Charge Point id", cp_filter)
        if not matched:
            return JSONResponse(content=[])
        query["cp_id"] = {"$in": matched}

    docs = list(session_collection.find(query, {"_id": 0, "cp_id": 1, "stop": 1, "is_Charging": 1}))
    if not docs:
        return JSONResponse(content=[])

    df = pd.DataFrame(docs)
    df["is_Charging"] = pd.to_numeric(df.get("is_Charging"), errors="coerce").fillna(0)

    if "cp_id" in df.columns:
        df["connector_std"] = df["cp_id"].apply(lambda x: cp_lookup.get(str(x), {}).get("connector_std", "Unknown"))

    if connector_type and connector_type.upper() not in ("COMBINED", "ALL"):
        ct = connector_type.upper()
        df = df[df["connector_std"].str.upper().str.contains(ct, na=False)]

    if df.empty:
        return JSONResponse(content=[])

    def _is_neg(row):
        if row.get("is_Charging", 0) != 1:
            return 0
        return 0 if row.get("stop") == "Successful" else 1

    df["is_negative"] = df.apply(_is_neg, axis=1).astype(int)

    result = []
    for cpid, grp in df.groupby("cp_id"):
        charging = int(grp["is_Charging"].sum())
        neg = int(grp["is_negative"].sum())
        result.append({
            "cpid": str(cpid),
            "chargingSessions": charging,
            "negativeStops": neg,
            "negativeStopPercentage": round(neg / charging * 100, 2) if charging > 0 else 0,
        })

    result.sort(key=lambda x: x["negativeStops"], reverse=True)
    return JSONResponse(content=json_safe(result))
