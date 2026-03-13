import io
import os
import re
import zipfile
from datetime import date, timedelta
from typing import List, Optional

import paramiko
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv

from app.db import cp_collection

load_dotenv()

router = APIRouter(prefix="/api/logs", tags=["logs"])

SSH_HOST = os.getenv("SSH_HOST", "zeonserver")
SSH_PORT = int(os.getenv("SSH_PORT", "22"))
SSH_USERNAME = os.getenv("SSH_USERNAME", "zeon")
SSH_PASSWORD = os.getenv("SSH_PASSWORD", "Zeon@2026")
BASE_LOG_PATH = os.getenv("SSH_BASE_LOG_PATH", "/home/zeon/Zeon_automation/ocpplog/processed")


# ─── Schemas ─────────────────────────────────────────────────────────────────

class DateSpec(BaseModel):
    year: str
    month: str
    day: str

class DownloadRequest(BaseModel):
    startDate: DateSpec
    endDate: Optional[DateSpec] = None
    cpid: Optional[str] = None
    cpids: Optional[List[str]] = None
    stationName: Optional[str] = None
    oemName: Optional[str] = None
    downloadFormat: Optional[str] = "separate"


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _get_date_range(start: DateSpec, end: DateSpec):
    dates = []
    current = date(int(start.year), int(start.month), int(start.day))
    last = date(int(end.year), int(end.month), int(end.day))
    while current <= last:
        dates.append(DateSpec(
            year=str(current.year),
            month=str(current.month).zfill(2),
            day=str(current.day).zfill(2),
        ))
        current += timedelta(days=1)
    return dates


def _normalize_cpids(cpids: list) -> list:
    return list({re.sub(r"^ocpp_", "", str(c).strip(), flags=re.IGNORECASE) for c in cpids if c})


def _get_cpids_for_station(station_name: str) -> list:
    if cp_collection is None:
        return []
    docs = list(cp_collection.find({
        "$or": [
            {"Location name/Station name": station_name},
            {"Station Alias Name": station_name}
        ]
    }))
    cpids = []
    for doc in docs:
        v = doc.get("Charge Point id") or doc.get("Charge Point ID") or doc.get("cpid")
        if v:
            cpids.append(re.sub(r"^ocpp_", "", str(v), flags=re.IGNORECASE))
    return list(set(cpids))


def _get_cpids_for_oem(oem_name: str) -> list:
    if cp_collection is None:
        return []
    docs = list(cp_collection.find({"OEM Name": oem_name}))
    cpids = []
    for doc in docs:
        v = doc.get("Charge Point id") or doc.get("Charge Point ID") or doc.get("cpid")
        if v:
            cpids.append(re.sub(r"^ocpp_", "", str(v), flags=re.IGNORECASE))
    return list(set(cpids))


def _matches_cpid(filename: str, normalized_cpids: list) -> bool:
    for c in normalized_cpids:
        if re.match(rf"^ocpp_{re.escape(c)}_.*\.csv$", filename, re.IGNORECASE):
            return True
    return False


def _extract_cpid_from_filename(filename: str) -> Optional[str]:
    m = re.match(r"^ocpp_(\d+)_.*\.csv$", filename, re.IGNORECASE)
    return m.group(1) if m else None


def _open_ssh():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(hostname=SSH_HOST, port=SSH_PORT, username=SSH_USERNAME, password=SSH_PASSWORD, timeout=30)
    return ssh


def _cpid_display(doc) -> dict:
    v = doc.get("Charge Point id") or doc.get("Charge Point ID") or doc.get("cpid", "")
    oem = doc.get("OEM Name", "N/A")
    power = doc.get("Power (kW)", "N/A")
    station = doc.get("Location name/Station name", "N/A")
    code = doc.get("Station Code", "")
    display = f"CPID: {v}"
    if code:
        display += f" ({code})"
    display += f" - {oem} - {power}kW"
    return {"cpid": str(v), "displayName": display, "oem": oem, "capacity": power, "station": station}


# ─── Station / OEM lookup endpoints ──────────────────────────────────────────

@router.get("/stations")
async def get_stations():
    if cp_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")
    docs = list(cp_collection.find({}, {"Location name/Station name": 1, "Station Alias Name": 1}))
    names: set = set()
    for doc in docs:
        n = doc.get("Location name/Station name") or doc.get("Station Alias Name")
        if n:
            names.add(n.strip())
    return {"stations": sorted(names), "count": len(names)}


@router.get("/stations/{station_name}/cpids")
async def get_station_cpids(station_name: str):
    if cp_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")
    docs = list(cp_collection.find({
        "$or": [
            {"Location name/Station name": station_name},
            {"Station Alias Name": station_name}
        ]
    }))
    seen: set = set()
    result = []
    for doc in docs:
        v = doc.get("Charge Point id") or doc.get("Charge Point ID") or doc.get("cpid")
        if not v or str(v) in seen:
            continue
        seen.add(str(v))
        result.append(_cpid_display(doc))
    return {"station": station_name, "cpids": result, "count": len(result)}


@router.get("/oems")
async def get_oems():
    if cp_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")
    docs = list(cp_collection.find({}, {"OEM Name": 1}))
    names: set = set()
    for doc in docs:
        n = doc.get("OEM Name")
        if n:
            names.add(n.strip())
    return {"oems": sorted(names), "count": len(names)}


@router.get("/oems/{oem_name}/cpids")
async def get_oem_cpids(oem_name: str):
    if cp_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")
    docs = list(cp_collection.find({"OEM Name": oem_name}))
    seen: set = set()
    result = []
    for doc in docs:
        v = doc.get("Charge Point id") or doc.get("Charge Point ID") or doc.get("cpid")
        if not v or str(v) in seen:
            continue
        seen.add(str(v))
        result.append(_cpid_display(doc))
    return {"oem": oem_name, "cpids": result, "count": len(result)}


# ─── Download endpoint ────────────────────────────────────────────────────────

@router.post("/download")
async def download_logs(req: DownloadRequest):
    end = req.endDate or req.startDate
    dates = _get_date_range(req.startDate, end)
    start = req.startDate
    fmt = req.downloadFormat or "separate"

    # Resolve CPIDs filter
    normalized_cpids: list = []
    if req.cpids:
        normalized_cpids = _normalize_cpids(req.cpids)
    elif req.oemName:
        normalized_cpids = _get_cpids_for_oem(req.oemName)
        if not normalized_cpids:
            raise HTTPException(status_code=404, detail=f"No charge points found for OEM: {req.oemName}")
    elif req.stationName:
        normalized_cpids = _get_cpids_for_station(req.stationName)
        if not normalized_cpids:
            raise HTTPException(status_code=404, detail=f"No charge points found for station: {req.stationName}")
    elif req.cpid:
        normalized_cpids = _normalize_cpids([req.cpid])

    # Build filename
    suffix = ""
    if req.stationName:
        suffix = f"_{re.sub(r'[^a-zA-Z0-9]', '_', req.stationName)}"
    elif normalized_cpids:
        suffix = f"_{normalized_cpids[0]}"
    filename = f"logs{suffix}_{start.year}-{start.month}-{start.day}_to_{end.year}-{end.month}-{end.day}.zip"

    try:
        ssh = _open_ssh()
        sftp = ssh.open_sftp()
        zip_buffer = io.BytesIO()
        has_files = False

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:

            if fmt == "merged":
                cpid_files: dict = {}  # cpid -> [(date_str, content)]

                for d in dates:
                    log_path = f"{BASE_LOG_PATH}/{d.year}/{d.month}/{d.day}"
                    try:
                        file_list = sftp.listdir_attr(log_path)
                    except FileNotFoundError:
                        continue
                    for f in file_list:
                        if not f.filename:
                            continue
                        if normalized_cpids and not _matches_cpid(f.filename, normalized_cpids):
                            continue
                        cpid_val = _extract_cpid_from_filename(f.filename)
                        if not cpid_val:
                            continue
                        try:
                            with sftp.open(f"{log_path}/{f.filename}", "rb") as rf:
                                content = rf.read().decode("utf-8", errors="replace")
                                date_str = f"{d.year}-{d.month}-{d.day}"
                                cpid_files.setdefault(cpid_val, []).append((date_str, content))
                                has_files = True
                        except Exception as e:
                            print(f"Error reading {log_path}/{f.filename}: {e}")

                for cpid_val, entries in cpid_files.items():
                    entries.sort(key=lambda x: x[0])
                    merged = ""
                    first = True
                    for date_str, content in entries:
                        if first:
                            merged = content
                            first = False
                        else:
                            lines = content.split("\n")
                            data = "\n".join(lines[1:])
                            if data.strip():
                                merged += "\n" + data.rstrip()
                    start_d = entries[0][0].replace("-", "")
                    end_d = entries[-1][0].replace("-", "")
                    zf.writestr(f"ocpp_{cpid_val}_{start_d}_to_{end_d}.csv", merged)

            else:
                for d in dates:
                    log_path = f"{BASE_LOG_PATH}/{d.year}/{d.month}/{d.day}"
                    try:
                        file_list = sftp.listdir_attr(log_path)
                    except FileNotFoundError:
                        continue
                    for f in file_list:
                        if not f.filename:
                            continue
                        if normalized_cpids and not _matches_cpid(f.filename, normalized_cpids):
                            continue
                        try:
                            with sftp.open(f"{log_path}/{f.filename}", "rb") as rf:
                                zf.writestr(f.filename, rf.read())
                                has_files = True
                        except Exception as e:
                            print(f"Error reading {log_path}/{f.filename}: {e}")

        sftp.close()
        ssh.close()

        if not has_files:
            raise HTTPException(status_code=404, detail="No log files found for the selected criteria and date(s)")

        zip_buffer.seek(0)
        return StreamingResponse(
            zip_buffer,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SSH connection failed: {str(e)}")


@router.get("/health")
async def health():
    return {"status": "ok", "message": "Log server is running"}
