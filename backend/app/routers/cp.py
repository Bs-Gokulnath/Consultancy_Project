import io
from fastapi import APIRouter, UploadFile, File, HTTPException, Form
from fastapi.responses import JSONResponse
import pandas as pd

from app.db import cp_collection
from app.processing.ocpp_processor import final_process, json_safe

router = APIRouter(prefix="/api/cp", tags=["cp"])


@router.post("/update-cp-report")
async def update_cp_report(file: UploadFile = File(...)):
    """
    Upload a CP report Excel/CSV to replace CP details in MongoDB.
    """
    if cp_collection is None:
        raise HTTPException(status_code=503, detail="MongoDB is not connected")

    contents = await file.read()
    ext = file.filename.split(".")[-1].lower()

    print(f"Received CP report: {file.filename} ({len(contents)/1024:.2f} KB)")

    if ext == "csv":
        df = pd.read_csv(io.BytesIO(contents))
    elif ext in ("xlsx", "xls"):
        df = pd.read_excel(io.BytesIO(contents))
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported file format: .{ext}")

    if "Charge Point id" not in df.columns:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid CP report. Missing 'Charge Point id'. Available: {df.columns.tolist()}",
        )

    old_count = cp_collection.count_documents({})
    if old_count > 0:
        cp_collection.delete_many({})

    records = df.to_dict("records")
    if records:
        cp_collection.insert_many(records)

    new_count = len(records)
    unique_ids = len(cp_collection.distinct("Charge Point id"))
    sample = [r.get("Charge Point id") for r in cp_collection.find({}, {"Charge Point id": 1, "_id": 0}).limit(5)]

    return JSONResponse(content={
        "status": "success",
        "message": "CP details updated successfully",
        "filename": file.filename,
        "statistics": {
            "total_records": new_count,
            "unique_cp_ids": unique_ids,
            "total_columns": len(df.columns),
            "previous_record_count": old_count,
        },
        "columns": df.columns.tolist(),
        "sample_cp_ids": sample,
    })


@router.get("/cp-details")
async def get_cp_details():
    """Get statistics about currently loaded CP details in MongoDB."""
    if cp_collection is None:
        return JSONResponse(content={
            "status": "error",
            "message": "MongoDB is not connected",
            "statistics": {"total_records": 0, "unique_cp_ids": 0, "total_columns": 0},
        })

    total = cp_collection.count_documents({})
    if total == 0:
        return JSONResponse(content={
            "status": "no_data",
            "message": "No CP details in MongoDB. Please upload a CP report.",
            "statistics": {"total_records": 0, "unique_cp_ids": 0, "total_columns": 0},
        })

    unique_ids = len(cp_collection.distinct("Charge Point id"))
    samples = list(cp_collection.find({}, {"_id": 0}).limit(5))
    columns = list(samples[0].keys()) if samples else []

    key_cols = ["Charge Point id", "Station Alias Name", "OEM Name", "Power (kW)", "Firmware Version"]
    avail = [c for c in key_cols if c in columns]
    if avail:
        samples = [{col: r.get(col) for col in avail} for r in samples]

    return JSONResponse(content={
        "status": "success",
        "statistics": {"total_records": total, "unique_cp_ids": unique_ids, "total_columns": len(columns)},
        "columns": columns,
        "sample_records": samples,
    })


@router.post("/process-file")
async def process_file(file: UploadFile = File(...), data_source: str = Form("cms")):
    """
    Process an uploaded OCPP log file (CSV or Excel).
    data_source: 'cms' (default) or 's3' (reverses row order before processing).
    """
    contents = await file.read()
    ext = file.filename.split(".")[-1].lower()

    if ext == "csv":
        df = pd.read_csv(io.BytesIO(contents))
    elif ext in ("xlsx", "xls"):
        df = pd.read_excel(io.BytesIO(contents))
    else:
        raise HTTPException(status_code=400, detail="Unsupported file format")

    print(f"Columns: {df.columns.tolist()} | Shape: {df.shape} | Source: {data_source}")

    if data_source.lower() == "s3":
        df = df.iloc[::-1].reset_index(drop=True)

    try:
        result = final_process(df)

        import json
        for c in range(1, 7):
            result[f"Connector{c}"] = json.loads(result[f"Connector{c}"])
        result["info"] = json.loads(result["info"]) if isinstance(result["info"], str) else result["info"]

        result = json_safe(result)
        return JSONResponse(content=result)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing file: {str(e)}")
