# =====================================================
# OCPP Log Processing Module
# Consolidated from Zeon_automation/main.py
# =====================================================

import json
import os
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd

from app.db import cp_collection, session_collection


# =====================================================
# JSON SAFE SERIALIZER
# =====================================================

def json_safe(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return float(obj)
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_safe(v) for v in obj]
    return obj


# =====================================================
# BUILD SUMMARY
# =====================================================

def build_summary(df, idle_errors=None):
    if df.empty:
        return {
            "Preparing Sessions": 0, "Charging Sessions": 0, "Successful Sessions": 0,
            "Failed / Error Stops": 0, "Incomplete Sessions": 0,
            "Successful Error Summary": {}, "Failed / Error Error Summary": {},
            "Idle Time Errors": idle_errors if idle_errors else [],
            "Remote Start": 0, "Auto Start": 0, "RFID Start": 0,
            "Peak Power Delivered (kW)": 0, "Avg Power per Session (kW)": 0,
            "Total Energy Delivered (kWh)": 0, "Avg Session Duration (mins)": 0,
        }

    power_kw = (
        pd.to_numeric(df["Power.Active.Import"], errors="coerce").dropna() / 1000
        if "Power.Active.Import" in df.columns else pd.Series(dtype=float)
    )

    total_energy = 0
    if "session_energy_delivered_kwh" in df.columns:
        total_energy = pd.to_numeric(df["session_energy_delivered_kwh"], errors="coerce").sum()

    avg_duration = 0
    if "session_duration_minutes" in df.columns:
        valid = pd.to_numeric(df["session_duration_minutes"], errors="coerce").dropna()
        if len(valid) > 0:
            avg_duration = round(valid.mean(), 2)

    if "stop" in df.columns and "all_errors" in df.columns:
        successful_error_summary = {}
        failed_error_summary = {}
        success_mask = df["stop"] == "Successful"
        failed_mask = df["stop"] == "Failed / Error"

        for errors in df.loc[success_mask, "all_errors"].dropna():
            if isinstance(errors, list):
                for ed in errors:
                    if isinstance(ed, dict):
                        for k, v in ed.items():
                            if k != "timestamp" and v and v not in ["None", "NoError"]:
                                successful_error_summary[v] = successful_error_summary.get(v, 0) + 1

        for errors in df.loc[failed_mask, "all_errors"].dropna():
            if isinstance(errors, list):
                for ed in errors:
                    if isinstance(ed, dict):
                        for k, v in ed.items():
                            if k != "timestamp" and v and v not in ["None", "NoError"]:
                                failed_error_summary[v] = failed_error_summary.get(v, 0) + 1

        successful_sessions = int((df["stop"] == "Successful").sum())
        failed_sessions = int((df["stop"] == "Failed / Error").sum())
        incomplete_sessions = int((df["stop"] == "Incomplete").sum())
    else:
        successful_error_summary = {}
        failed_error_summary = {}
        successful_sessions = failed_sessions = incomplete_sessions = 0

    return {
        "Preparing Sessions": int(df["is_Preparing"].sum()) if "is_Preparing" in df.columns else 0,
        "Charging Sessions": int(df["is_Charging"].sum()) if "is_Charging" in df.columns else 0,
        "Successful Sessions": successful_sessions,
        "Failed / Error Stops": failed_sessions,
        "Incomplete Sessions": incomplete_sessions,
        "Successful Error Summary": successful_error_summary,
        "Failed / Error Error Summary": failed_error_summary,
        "Idle Time Errors": idle_errors if idle_errors else [],
        "Remote Start": int(df["is_REMOTE_Start"].sum()) if "is_REMOTE_Start" in df.columns else 0,
        "Auto Start": int(df["is_Auto_Start"].sum()) if "is_Auto_Start" in df.columns else 0,
        "RFID Start": int(df["is_RFID_Start"].sum()) if "is_RFID_Start" in df.columns else 0,
        "Peak Power Delivered (kW)": round(power_kw.max(), 2) if not power_kw.empty else 0,
        "Avg Power per Session (kW)": round(power_kw.mean(), 2) if not power_kw.empty else 0,
        "Total Energy Delivered (kWh)": round(total_energy, 2),
        "Avg Session Duration (mins)": avg_duration,
    }


# =====================================================
# CP DETAILS LOOKUP
# =====================================================

def cp_details(cp_id):
    if cp_collection is None:
        return pd.DataFrame()
    doc = cp_collection.find_one({"Charge Point id": cp_id}, {"_id": 0})
    if doc is None:
        return pd.DataFrame()
    df = pd.DataFrame([doc])
    desired = ["Station Alias Name", "Charge Point id", "OEM Name", "Power (kW)", "Firmware Version", "Connector Standard(AC/DC)"]
    available = [c for c in desired if c in df.columns]
    return df[available] if available else df


def date_details(date_col):
    return {"start_date": min(date_col), "end_date": max(date_col)}


# =====================================================
# DATETIME PARSER
# =====================================================

def parse_ocpp_datetime(col):
    s = (
        col.astype(str)
        .str.replace(" IST", "", regex=False)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    return pd.to_datetime(s, format="mixed", dayfirst=True, errors="coerce")


# =====================================================
# GET COMBINED DATAFRAME (for filepath processing)
# =====================================================

def get_combined_df(current_file_path):
    filename = os.path.basename(current_file_path)
    name = filename.replace(".csv", "")
    parts = name.split("_")
    cpid = parts[1]
    date_str = parts[2]
    current_date = datetime.strptime(date_str, "%Y-%m-%d")
    prev_date = current_date - timedelta(days=1)
    processed_dir = current_file_path.split("/processed/")[0] + "/processed"
    prev_path = os.path.join(
        processed_dir,
        prev_date.strftime("%Y"), prev_date.strftime("%m"), prev_date.strftime("%d"),
        f"ocpp_{cpid}_{prev_date.strftime('%Y-%m-%d')}.csv",
    )
    dfs = []
    if os.path.exists(prev_path):
        dfs.append(pd.read_csv(prev_path))
    dfs.append(pd.read_csv(current_file_path))
    return pd.concat(dfs, ignore_index=True)


# =====================================================
# MAIN PROCESS FUNCTION
# =====================================================

def final_process(df):
    df = df.copy()
    dt_real = parse_ocpp_datetime(df["real_time"])
    dt_recv = parse_ocpp_datetime(df["received_time"])

    df["date"] = dt_real.dt.strftime("%d/%m/%Y")
    df["real_time"] = dt_real.dt.strftime("%H:%M:%S")
    df["received_time"] = dt_recv.dt.strftime("%H:%M:%S")
    df["real_datetime"] = dt_real

    cols = df.columns.tolist()
    cols.remove("date")
    cols.insert(1, "date")
    df = df[cols]

    payload_str = df["payLoadData"].astype(str)
    df["status"] = payload_str.str.extract(r'"status"\s*:\s*"([^"]+)"', expand=False)
    connector_match = payload_str.str.extract(r'"connectorId"\s*:\s*(\d+)', expand=False)
    df["connectorId"] = connector_match
    tid1 = payload_str.str.extract(r'"transactionId\\*"\s*:\s*(\d+)', expand=False)
    tid2 = payload_str.str.extract(r'"transactionId"\s*:\s*(\d+)', expand=False)
    df["transactionId"] = tid1.fillna(tid2)
    idtag_match = payload_str.str.extract(r'"idTag"\s*:\s*"([^"]+)"', expand=False)
    has_idtaginfo = payload_str.str.contains("idTagInfo", na=False)
    df["idTag"] = idtag_match.where(~has_idtaginfo, None)
    df["meterStart"] = payload_str.str.extract(r'"meterStart"\s*:\s*(\d+)', expand=False)
    df["meterStop"] = payload_str.str.extract(r'"meterStop"\s*:\s*(\d+)', expand=False)
    df["errorCode"] = payload_str.str.extract(r'"errorCode"\s*:\s*"([^"]+)"', expand=False)
    df["info"] = payload_str.str.extract(r'"info"\s*:\s*"([^"]+)"', expand=False)
    df["vendorErrorCode"] = payload_str.str.extract(r'"vendorErrorCode"\s*:\s*"([^"]+)"', expand=False)
    df["reason"] = payload_str.str.extract(r'"reason"\s*:\s*"([^"]+)"', expand=False)
    sr1 = payload_str.str.extract(r'"StopReason"\s*:\s*"?([^",}]+)"?', expand=False)
    sr2 = payload_str.str.extract(r'StopReason:([^",}]+)', expand=False)
    df["StopReason"] = sr1.fillna(sr2).astype(object).str.strip()

    # Fill missing connectorId via transactionId mapping
    for tid in df["transactionId"].dropna().unique():
        rows_with = df.loc[(df["transactionId"] == tid) & (df["connectorId"].notna())]
        if not rows_with.empty:
            cval = rows_with["connectorId"].iloc[0]
            mask = (df["transactionId"] == tid) & (df["connectorId"].isna())
            if mask.any():
                df.loc[mask, "connectorId"] = cval

    ALLOWED_ATTRIBUTES = {
        ("Current.Import", "EV"): "Current.Import_EV",
        ("Current.Import", "Outlet"): "Current.Import_Outlet",
        ("Energy.Active.Import.Register", None): "Energy.Active.Import.Register",
        ("Power.Active.Import", None): "Power.Active.Import",
        ("SoC", "EV"): "SoC_EV",
        ("Voltage", "EV"): "Voltage_EV",
        ("Voltage", "Inlet"): "Voltage_Inlet",
        ("Voltage", "Outlet"): "Voltage_Outlet",
        ("Temperature", "Cable"): "Temperature_Cable",
    }

    def extract_selected_ocpp_metrics(json_text):
        result = {}
        if not isinstance(json_text, str):
            return result
        try:
            payload = json.loads(json_text)
        except Exception:
            return result
        if isinstance(payload, dict) and "payload" in payload and isinstance(payload["payload"], str):
            try:
                payload = json.loads(payload["payload"])
            except Exception:
                return result
        if not isinstance(payload, dict):
            return result
        for mv in payload.get("meterValue", []):
            for sv in mv.get("sampledValue", []):
                measurand = sv.get("measurand")
                location = sv.get("location")
                value = sv.get("value")
                unit = sv.get("unit")
                if value is None:
                    continue
                try:
                    numeric_value = float(value)
                except Exception:
                    numeric_value = value
                for key_tuple in [(measurand, location), (measurand, None)]:
                    if key_tuple in ALLOWED_ATTRIBUTES:
                        attr = ALLOWED_ATTRIBUTES[key_tuple]
                        if attr == "Power.Active.Import" and isinstance(numeric_value, (int, float)):
                            if unit == "kWh":
                                result[attr] = numeric_value * 1000
                            elif unit == "Wh":
                                result[attr] = numeric_value
                            else:
                                result[attr] = value
                        else:
                            result[attr] = value
                        break
        return result

    def find_json_column(df):
        for col in df.columns:
            sample = df[col].dropna().head(100)
            for val in sample:
                if isinstance(val, str):
                    try:
                        parsed = json.loads(val)
                        if isinstance(parsed, dict) and "meterValue" in parsed:
                            return col
                        if isinstance(parsed, dict) and "payload" in parsed:
                            try:
                                nested = json.loads(parsed["payload"])
                                if isinstance(nested, dict) and "meterValue" in nested:
                                    return col
                            except Exception:
                                pass
                    except Exception:
                        pass
        if "payLoadData" in df.columns:
            for val in df["payLoadData"].dropna().head(20):
                if isinstance(val, str):
                    try:
                        if isinstance(json.loads(val), dict):
                            return "payLoadData"
                    except Exception:
                        pass
        return None

    json_col = find_json_column(df)
    if json_col is None:
        raise ValueError("No OCPP MeterValues JSON column found")

    extracted = df[json_col].apply(extract_selected_ocpp_metrics)
    df = pd.concat([df, pd.DataFrame(extracted.tolist())], axis=1)

    tl = [v for v in df["transactionId"].unique() if v is not None]
    dt = {}
    for i in tl:
        x = df.loc[df["transactionId"] == i, "connectorId"].unique()
        y = x[pd.notna(x)]
        if len(y) > 0:
            dt[i] = y[0]

    def transferConnectId(row):
        if row["connectorId"] is not None:
            return row["connectorId"]
        if row["transactionId"] in dt:
            return str(dt[row["transactionId"]])

    df["connectorId"] = df.apply(transferConnectId, axis=1)

    l = list(df[(df["command"] == "AuthorizeResponse") & (df["status"] == "Invalid")]["Id"])
    df = df[~df["Id"].isin(l)]

    l = list(df[(df["command"] == "StartTransactionResponse") & (df["status"] == "Accepted")]["Id"])
    df["status"] = df.apply(lambda r: "Accepted" if r["Id"] in l else r["status"], axis=1)

    l = list(df[(df["command"] == "RemoteStartTransactionResponse") & (df["status"] == "Accepted")]["Id"])
    df["status"] = df.apply(lambda r: "Accepted" if r["Id"] in l else r["status"], axis=1)

    df["status"] = df.apply(
        lambda r: "meterStart" if r["command"] == "StartTransactionRequest" and r["status"] == "Accepted" else r["status"],
        axis=1,
    )

    l = list(df[(df["command"] == "AuthorizeResponse") & (df["status"] == "Accepted")]["Id"])
    df["status"] = df.apply(lambda r: "Accepted" if r["Id"] in l else r["status"], axis=1)

    df["S.No"] = df.index + 1
    df = df.sort_values(by="S.No", ascending=False)
    df.drop(columns=["S.No"], inplace=True)

    def idtag_update(index, connector):
        df.loc[df.index[index], "connectorId"] = connector

    for i in range(len(df)):
        x = df.iloc[i]
        if x["command"] == "StatusNotificationRequest" and x["status"] == "Preparing":
            d = {}
            c = x["connectorId"]
            while True:
                i += 1
                if i >= len(df):
                    break
                if df.iloc[i]["command"] == "AuthorizeRequest" and df.iloc[i]["status"] == "Accepted":
                    d[df.iloc[i]["idTag"]] = i
                if df.iloc[i]["command"] == "StartTransactionRequest" and df.iloc[i]["status"] == "meterStart" and df.iloc[i]["connectorId"] == c:
                    if df.iloc[i]["idTag"] in d:
                        idtag_update(d[df.iloc[i]["idTag"]], c)
                        break
                if df.iloc[i]["status"] in ["Available", "Finishing"] and df.iloc[i]["connectorId"] == c:
                    break

    mask = (df["command"] == "StartTransactionResponse") & (df["status"] == "meterStart")
    tid_mapping = df.loc[mask, ["Id", "transactionId"]].set_index("Id")["transactionId"].to_dict()
    df["transactionId"] = df["Id"].map(tid_mapping).fillna(df["transactionId"])

    mask = (df["command"] == "RemoteStopTransactionResponse") & (df["status"] == "Accepted")
    accepted_ids = set(df.loc[mask, "Id"].tolist())
    df.loc[df["Id"].isin(accepted_ids), "status"] = "Accepted"

    df = df[~df["command"].isin([
        "RemoteStartTransactionResponse", "AuthorizeResponse",
        "RemoteStopTransactionResponse", "HeartbeatRequest", "HeartbeatResponse",
    ])]

    conditions = [
        (df["command"] == "StartTransactionRequest") & (df["idTag"].astype(str).str.contains("VID", na=False)),
        (df["command"] == "StartTransactionRequest") & (df["idTag"].astype(str).str.len() == 8),
        (df["command"] == "StartTransactionRequest"),
        (df["command"] == "RemoteStopTransactionRequest") & (df["status"] == "Accepted"),
        (df["status"] == "Charging") & (df["info"] == "100%SOC"),
        df["payLoadData"].astype(str).str.contains("meterStop", na=False),
    ]
    choices = ["Auto-Start", "RFID-Start", "REMOTE-Start", "REMOTE-Stop", "FullCharge-Stop", "meterStop"]
    df["status"] = np.select(conditions, choices, default=df["status"])

    mask = df["command"] == "StartTransactionRequest"
    connector_mapping = df.loc[mask, ["Id", "connectorId"]].set_index("Id")["connectorId"].to_dict()
    mask = df["command"] == "StartTransactionResponse"
    df.loc[mask, "connectorId"] = df.loc[mask, "Id"].map(connector_mapping).fillna(df.loc[mask, "connectorId"])

    df1 = df[df["connectorId"].isin(["1", "0"])]
    df2 = df[df["connectorId"].isin(["2", "0"])]
    df3 = df[df["connectorId"].isin(["3", "0"])]
    df4 = df[df["connectorId"].isin(["4", "0"])]
    df5 = df[df["connectorId"].isin(["5", "0"])]
    df6 = df[df["connectorId"].isin(["6", "0"])]

    # ─── Idle time error detection ───────────────────────────────────────────

    def detect_idle_errors(sf, sessions_df):
        if sf.empty or sessions_df.empty:
            return []
        sf_reset = sf.reset_index(drop=True)
        is_in_session = np.zeros(len(sf_reset), dtype=bool)
        for _, session in sessions_df.iterrows():
            start = int(session["Session_Start"])
            end = int(session["Error_Window_End"]) if pd.notna(session.get("Error_Window_End")) else int(session["Session_Stop"])
            start = max(0, start)
            end = min(len(sf_reset) - 1, end)
            if start <= end:
                is_in_session[start: end + 1] = True
        idle_df = sf_reset[~is_in_session].copy()
        if idle_df.empty:
            return []
        error_cols = ["errorCode", "info", "vendorErrorCode", "reason", "StopReason"]
        valid_cols = [c for c in error_cols if c in idle_df.columns]
        if not valid_cols:
            return []
        ignore_values = ["", "None", "nan", "NoError", None]
        has_error_mask = pd.Series(False, index=idle_df.index)
        for col in valid_cols:
            col_series = idle_df[col].astype(str).str.strip()
            has_error_mask |= ~col_series.isin(ignore_values) & (col_series != "nan")
        error_rows = idle_df[has_error_mask]
        idle_errors = []
        for idx, row in error_rows.iterrows():
            error_details = {}
            has_error = False
            for col in valid_cols:
                val = row[col]
                if pd.notna(val) and str(val).strip() not in ignore_values and str(val) != "nan":
                    error_details[col] = str(val)
                    has_error = True
            if has_error:
                ts = row.get("real_datetime")
                entry = {
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(ts) else None,
                    "command": str(row.get("command")) if pd.notna(row.get("command")) else None,
                    "status": str(row.get("status")) if pd.notna(row.get("status")) else None,
                }
                entry.update(error_details)
                idle_errors.append(entry)
        return idle_errors

    # ─── Session closing logic ────────────────────────────────────────────────

    def report_df(sf):
        if sf.empty or len(sf) == 0:
            return pd.DataFrame()

        sf_reset = sf.reset_index(drop=True)
        session_starts = []
        seen_tids = set()

        if "command" in sf_reset.columns and "transactionId" in sf_reset.columns:
            start_tx = sf_reset[
                (sf_reset["command"] == "StartTransactionRequest") & (sf_reset["transactionId"].notna())
            ]
            for idx, row in start_tx.iterrows():
                tid = str(row["transactionId"])
                if tid not in seen_tids and tid != "-1":
                    session_starts.append(idx)
                    seen_tids.add(tid)

        for prep_idx in sf_reset.index[sf_reset["status"] == "Preparing"].tolist():
            if "transactionId" in sf_reset.columns:
                nearby = sf_reset.iloc[prep_idx: min(prep_idx + 20, len(sf_reset))]["transactionId"].dropna()
                if not nearby.empty:
                    tid = str(nearby.iloc[0])
                    if tid not in seen_tids and tid != "-1":
                        session_starts.append(prep_idx)
                        seen_tids.add(tid)
                else:
                    if not session_starts or (prep_idx - session_starts[-1]) > 5:
                        session_starts.append(prep_idx)
            else:
                session_starts.append(prep_idx)

        starts = sorted(session_starts)
        if not starts:
            return pd.DataFrame()

        sessions = []
        for i, start_idx in enumerate(starts):
            session_info = {"Session_Start": start_idx, "Session_Stop": None, "Stop_Type": None,
                            "Error_Window_End": None, "Session_TransactionId": None}
            search_end = starts[i + 1] if i + 1 < len(starts) else len(sf_reset)
            search_df = sf_reset.iloc[start_idx:search_end]

            session_tid = None
            if "transactionId" in search_df.columns:
                stx = search_df[search_df["command"].isin(["StartTransactionRequest", "StartTransactionResponse"]) & search_df["transactionId"].notna()]
                if not stx.empty:
                    session_tid = str(stx["transactionId"].iloc[0])
                    session_info["Session_TransactionId"] = session_tid
                else:
                    tids = search_df["transactionId"].dropna()
                    if not tids.empty:
                        session_tid = str(tids.iloc[0])
                        session_info["Session_TransactionId"] = session_tid

            primary_stop_idx = None
            if session_tid and "transactionId" in search_df.columns:
                meter_stops = search_df[(search_df["status"] == "meterStop") & (search_df["transactionId"].astype(str) == session_tid)]
                if not meter_stops.empty:
                    primary_stop_idx = meter_stops.index[0]
                    session_info["Stop_Type"] = "meterStop"

            if primary_stop_idx is None:
                status_stops = search_df[search_df["status"].isin(["Available", "Faulted", "Finishing"])].index
                if len(status_stops) > 0:
                    primary_stop_idx = status_stops[0]
                    session_info["Stop_Type"] = sf_reset.loc[primary_stop_idx, "status"]

            if primary_stop_idx is None:
                last_idx = search_end - 1
                last_status = sf_reset.loc[last_idx, "status"] if last_idx < len(sf_reset) else None
                if last_status == "Charging":
                    session_info["Stop_Type"] = "Incomplete"
                    primary_stop_idx = last_idx
                else:
                    primary_stop_idx = search_end - 1
                    session_info["Stop_Type"] = "No_Clear_Stop"

            session_info["Session_Stop"] = primary_stop_idx

            if "real_datetime" in sf_reset.columns:
                stop_time = sf_reset.loc[primary_stop_idx, "real_datetime"]
                if pd.notna(stop_time):
                    window_end_time = stop_time + timedelta(minutes=2)
                    remaining = sf_reset.iloc[primary_stop_idx:search_end]
                    window_events = remaining[remaining["real_datetime"] <= window_end_time]
                    session_info["Error_Window_End"] = window_events.index[-1] if len(window_events) > 0 else primary_stop_idx
                else:
                    session_info["Error_Window_End"] = primary_stop_idx
            else:
                session_info["Error_Window_End"] = primary_stop_idx

            sessions.append(session_info)

        status_cols = {"is_Preparing": "Preparing", "is_Auto_Start": "Auto-Start",
                       "is_REMOTE_Start": "REMOTE-Start", "is_RFID_Start": "RFID-Start", "is_Charging": "Charging"}
        single_value_cols = ["errorCode", "info", "vendorErrorCode", "reason", "StopReason"]
        max_value_cols = {"Power.Active.Import": "Power.Active.Import", "SoC_EV": "SoC_EV"}

        xf = pd.DataFrame(sessions)
        for col in status_cols:
            xf[col] = 0
        for col in single_value_cols:
            xf[col] = None
        for col in max_value_cols:
            xf[col] = None
        xf["transactionId"] = None
        xf["session_start_time"] = None
        xf["session_end_time"] = None
        xf["all_errors"] = None
        xf["session_duration_minutes"] = None
        xf["session_energy_delivered_kwh"] = None
        xf["session_peak_power_kw"] = None
        xf["cp_id"] = None
        xf["connector_id"] = None

        for i in range(len(xf)):
            start = int(xf.loc[i, "Session_Start"])
            stop = int(xf.loc[i, "Session_Stop"])
            ew_end = int(xf.loc[i, "Error_Window_End"]) if pd.notna(xf.loc[i, "Error_Window_End"]) else stop
            session_df = sf_reset.iloc[start: stop + 1]
            error_window_df = sf_reset.iloc[stop: ew_end + 1]
            full_df = sf_reset.iloc[start: ew_end + 1]
            if session_df.empty:
                continue

            if "cp_id" in session_df.columns:
                cp_ids = session_df["cp_id"].dropna()
                if not cp_ids.empty:
                    xf.loc[i, "cp_id"] = str(cp_ids.iloc[0])
            if "connectorId" in session_df.columns:
                cids = session_df["connectorId"].dropna()
                if not cids.empty:
                    xf.loc[i, "connector_id"] = str(cids.iloc[0])

            if "real_datetime" in session_df.columns:
                st = session_df["real_datetime"].dropna()
                if not st.empty:
                    s_dt = st.iloc[0]
                    xf.loc[i, "session_start_time"] = s_dt.strftime("%Y-%m-%d %H:%M:%S")
                et = error_window_df["real_datetime"].dropna()
                if not et.empty:
                    e_dt = et.iloc[-1]
                    xf.loc[i, "session_end_time"] = e_dt.strftime("%Y-%m-%d %H:%M:%S")
                    if not st.empty:
                        dur = e_dt - s_dt
                        xf.loc[i, "session_duration_minutes"] = round(dur.total_seconds() / 60, 2)

            statuses = session_df["status"].dropna().unique()
            for out_col, sname in status_cols.items():
                xf.loc[i, out_col] = int(sname in statuses)

            start_tx_rows = session_df[session_df["command"] == "StartTransactionRequest"]
            if not start_tx_rows.empty and "idTag" in start_tx_rows.columns:
                id_tag = start_tx_rows["idTag"].dropna()
                if not id_tag.empty:
                    actual_tag = str(id_tag.iloc[0])
                    xf.loc[i, "is_Auto_Start"] = 0
                    xf.loc[i, "is_REMOTE_Start"] = 0
                    xf.loc[i, "is_RFID_Start"] = 0
                    if "VID" in actual_tag:
                        xf.loc[i, "is_Auto_Start"] = 1
                    elif len(actual_tag) == 8:
                        xf.loc[i, "is_RFID_Start"] = 1
                    else:
                        xf.loc[i, "is_REMOTE_Start"] = 1

            # TransactionId extraction
            forward_end = starts[i + 1] if i + 1 < len(starts) else len(sf_reset)
            already_assigned = set(xf.loc[:i - 1, "transactionId"].dropna().astype(str)) if i > 0 else set()
            backward_start = max(starts[i - 1] if i > 0 else 0, start - 200)
            session_cid = xf.loc[i, "connector_id"]
            tid_found = None

            if "transactionId" in sf_reset.columns:
                fwd = sf_reset.iloc[start:forward_end]
                for cmd in ["StartTransactionRequest", "StartTransactionResponse", "StopTransactionRequest"]:
                    if "command" in fwd.columns:
                        rows = fwd[(fwd["command"] == cmd) & fwd["transactionId"].notna()]
                        if already_assigned:
                            rows = rows[~rows["transactionId"].astype(str).isin(already_assigned)]
                        if session_cid and cmd == "StartTransactionRequest":
                            rows = rows[rows["connectorId"].astype(str) == session_cid]
                        if not rows.empty:
                            tid_found = rows["transactionId"].iloc[0]
                            break
                if not tid_found:
                    fwd_tids = fwd["transactionId"].dropna()
                    if already_assigned:
                        fwd_tids = fwd_tids[~fwd_tids.astype(str).isin(already_assigned)]
                    if not fwd_tids.empty:
                        tid_found = fwd_tids.iloc[0]
                if not tid_found:
                    bwd = sf_reset.iloc[backward_start:start]
                    if "command" in bwd.columns:
                        for cmd in ["StartTransactionResponse", "StartTransactionRequest"]:
                            rows = bwd[(bwd["command"] == cmd) & bwd["transactionId"].notna()]
                            if already_assigned:
                                rows = rows[~rows["transactionId"].astype(str).isin(already_assigned)]
                            if not rows.empty:
                                if session_cid:
                                    matching = rows[rows["connectorId"].astype(str) == session_cid]
                                    if not matching.empty:
                                        tid_found = matching["transactionId"].iloc[-1]
                                        break
                                if not tid_found:
                                    tid_found = rows["transactionId"].iloc[-1]
                                    break

            if tid_found is not None:
                xf.loc[i, "transactionId"] = tid_found

            # Collect all errors with timestamps
            all_errors = []
            for idx2 in full_df.index:
                row = full_df.loc[idx2]
                ec = row.get("errorCode")
                inf = row.get("info")
                ve = row.get("vendorErrorCode")
                re = row.get("reason")
                sr = row.get("StopReason")
                ts = row.get("real_datetime")
                has_e = any(pd.notna(v) and str(v).strip() not in ["", "None", "nan", "NoError"] for v in [ec, inf, ve, re, sr])
                if has_e:
                    ed = {}
                    if pd.notna(ts):
                        ed["timestamp"] = ts.strftime("%Y-%m-%d %H:%M:%S")
                    for fname, fval in [("errorCode", ec), ("info", inf), ("vendorErrorCode", ve), ("reason", re), ("StopReason", sr)]:
                        if pd.notna(fval) and str(fval).strip() not in ["", "None", "nan", "NoError"]:
                            ed[fname] = str(fval)
                    if len(ed) > 1:
                        all_errors.append(ed)
            xf.at[i, "all_errors"] = all_errors if all_errors else None

            # Energy delivered
            ms_start = None
            ms_stop = None
            if "meterStart" in session_df.columns:
                ms = pd.to_numeric(session_df["meterStart"], errors="coerce").dropna()
                if not ms.empty:
                    ms_start = ms.iloc[0]
            if "meterStop" in full_df.columns:
                ms = pd.to_numeric(full_df["meterStop"], errors="coerce").dropna()
                if not ms.empty:
                    ms_stop = ms.iloc[-1]
            if ms_stop is None and "Energy.Active.Import.Register" in full_df.columns:
                ev = pd.to_numeric(full_df["Energy.Active.Import.Register"], errors="coerce").dropna()
                if not ev.empty:
                    ms_stop = ev.iloc[-1]
            if ms_start is not None and ms_stop is not None:
                xf.loc[i, "session_energy_delivered_kwh"] = round((ms_stop - ms_start) / 1000, 3)

            # Peak power
            if "Power.Active.Import" in full_df.columns:
                pv = pd.to_numeric(full_df["Power.Active.Import"], errors="coerce").dropna()
                if not pv.empty:
                    xf.loc[i, "session_peak_power_kw"] = round(pv.max() / 1000, 2)

            for col in single_value_cols:
                if col in error_window_df.columns:
                    wv = error_window_df[col].dropna()
                    if not wv.empty:
                        xf.loc[i, col] = wv.iloc[-1]
                        continue
                if col in session_df.columns:
                    sv = session_df[col].dropna()
                    xf.loc[i, col] = sv.iloc[-1] if not sv.empty else None

            for out_col, src_col in max_value_cols.items():
                if src_col in session_df.columns:
                    xf.loc[i, out_col] = pd.to_numeric(session_df[src_col], errors="coerce").max()

        df_session_cols = [
            "Session_Start", "Session_Stop", "Stop_Type", "Error_Window_End",
            "is_Preparing", "is_Auto_Start", "is_REMOTE_Start", "is_RFID_Start", "is_Charging",
            "transactionId", "session_start_time", "session_end_time",
            "session_duration_minutes", "session_energy_delivered_kwh", "session_peak_power_kw",
            "all_errors", "cp_id", "connector_id",
        ]
        df_session = xf[df_session_cols].copy()

        agg_dict = {}
        for col in ["errorCode", "info", "vendorErrorCode", "reason", "StopReason"]:
            if col in xf.columns:
                agg_dict[col] = "first"
        for col in ["Power.Active.Import", "SoC_EV"]:
            if col in xf.columns:
                agg_dict[col] = "max"

        if agg_dict:
            df_tx = xf.groupby("transactionId", dropna=True, as_index=False).agg(agg_dict)
        else:
            df_tx = pd.DataFrame(columns=["transactionId"])

        return df_session.merge(df_tx, on="transactionId", how="left")

    # ─── Process all connectors ───────────────────────────────────────────────

    dfs = {1: df1, 2: df2, 3: df3, 4: df4, 5: df5, 6: df6}
    processed = {c: report_df(dfs[c]) for c in range(1, 7)}

    idle_errors = {c: [] for c in range(1, 7)}
    for c in range(1, 7):
        if not processed[c].empty and all(col in processed[c].columns for col in ["Session_Start", "Session_Stop", "Error_Window_End"]):
            idle_errors[c] = detect_idle_errors(dfs[c], processed[c])

    cols_to_drop = ["Session_Start", "Session_Stop", "Error_Window_End"]
    for c in range(1, 7):
        if not processed[c].empty:
            existing = [col for col in cols_to_drop if col in processed[c].columns]
            if existing:
                processed[c] = processed[c].drop(columns=existing)

    # ─── Session classification ───────────────────────────────────────────────

    def set_stop(row):
        try:
            stop_type = row.get("Stop_Type")
            if stop_type == "Incomplete":
                return "Incomplete"
            if row.get("is_Charging", 0) == 0:
                return None
            soc = pd.to_numeric(row.get("SoC_EV"), errors="coerce")
            if pd.notna(soc) and soc >= 99.0:
                return "Successful"
            reason = row.get("reason")
            stop_reason = row.get("StopReason")
            primary = reason if (pd.notna(reason) and str(reason).strip() not in ["", "None", "nan"]) else stop_reason
            if pd.notna(primary) and str(primary).strip() not in ["", "None", "nan"]:
                ps = str(primary).strip()
                if ps.lower() in ["reboot", "powerloss"]:
                    return "Successful"
                if ps in ["Local", "Remote", "UserRequestedStop", "NoError", "Reason:NoError"]:
                    return "Successful"
                return "Failed / Error"
            has_real_errors = False
            all_errs = row.get("all_errors")
            if all_errs and isinstance(all_errs, list):
                for ed in all_errs:
                    if isinstance(ed, dict):
                        for k, v in ed.items():
                            if k != "timestamp" and v:
                                if str(v).lower() in ["reboot", "powerloss"]:
                                    continue
                                if str(v) not in ["NoError", "Local", "Remote", "UserRequestedStop", "None",
                                                  "StopReason:NoError", "StopReason:Local", "StopReason:Remote",
                                                  "StopReason:UserRequestedStop"]:
                                    has_real_errors = True
                                    break
                    if has_real_errors:
                        break
            if stop_type == "Faulted" or has_real_errors:
                return "Failed / Error"
            return "Successful"
        except Exception as e:
            print(f"Error in set_stop: {e}")
            return "Failed / Error"

    for c in range(1, 7):
        if not processed[c].empty:
            processed[c]["stop"] = processed[c].apply(set_stop, axis=1)

    def set_vendor_error(row):
        try:
            if row["is_Charging"] == 0:
                return "Precharging Failure"
            all_errs = row.get("all_errors")
            if all_errs and isinstance(all_errs, list) and len(all_errs) > 0:
                first = all_errs[0]
                if isinstance(first, dict):
                    for k, v in first.items():
                        if k != "timestamp" and v:
                            return v
            for field in ["info", "vendorErrorCode", "StopReason"]:
                val = row.get(field)
                if pd.notna(val) and val not in ["", "NoError"]:
                    return val
            if row.get("reason") == "EVDisconnected":
                soc = pd.to_numeric(row.get("SoC_EV"), errors="coerce")
                if pd.notna(soc) and soc < 99.0:
                    return "EVDisconnected"
            return None
        except Exception:
            return None

    for c in range(1, 7):
        if not processed[c].empty:
            processed[c]["vendorErrorCode"] = processed[c].apply(set_vendor_error, axis=1)

    # ─── Save session data to MongoDB ─────────────────────────────────────────

    if session_collection is not None:
        try:
            cp_id_val = str(df["cp_id"].iloc[0]) if "cp_id" in df.columns and len(df) > 0 else None
            now = datetime.now()
            for c in range(1, 7):
                if not processed[c].empty:
                    for _, sess in processed[c].iterrows():
                        doc = {"cp_id": cp_id_val, "connector_id": c, "uploaded_at": now, **sess.to_dict()}
                        session_collection.replace_one(
                            {"cp_id": doc["cp_id"], "connector_id": c, "session_start_time": doc.get("session_start_time")},
                            doc, upsert=True,
                        )
        except Exception as e:
            print(f"Failed to save session data: {e}")

    # ─── Build result ─────────────────────────────────────────────────────────

    connector_json = {c: processed[c].to_json(orient="records", indent=4) for c in range(1, 7)}
    reports = {c: json_safe(build_summary(processed[c], idle_errors[c])) for c in range(1, 7)}

    cp_id_val = None
    if "cp_id" in df.columns and len(df) > 0:
        cp_id_val = str(df["cp_id"].iloc[0])

    info_data = "[]"
    if cp_id_val:
        try:
            info_data = cp_details(cp_id_val).to_json(orient="records", indent=4)
        except Exception:
            info_data = "[]"

    date_info = date_details(df["date"]) if "date" in df.columns and len(df) > 0 else {}

    result = {"info": info_data, "date": date_info}
    for c in range(1, 7):
        result[f"Connector{c}"] = connector_json[c]
        result[f"report_{c}"] = reports[c]
    return result
