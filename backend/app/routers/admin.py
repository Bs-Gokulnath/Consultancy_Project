from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, EmailStr
from typing import Optional
from datetime import datetime
from bson import ObjectId

from app.db import user_collection
from app.routers.auth import get_admin_user

router = APIRouter(prefix="/api/admin", tags=["admin"])

PRIMARY_ADMINS = ["madhan@zeoncharging.com", "techcrivo@gmail.com"]


# ─── Schemas ─────────────────────────────────────────────────────────────────

class AddUserRequest(BaseModel):
    email: EmailStr
    role: Optional[str] = "user"

class UpdateRoleRequest(BaseModel):
    role: str


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _serialize_user(u: dict) -> dict:
    return {
        "id": str(u["_id"]),
        "email": u.get("email"),
        "role": u.get("role", "user"),
        "addedBy": u.get("addedBy"),
        "isActive": u.get("isActive", True),
        "createdAt": u.get("createdAt", datetime.utcnow()).isoformat(),
        "updatedAt": u.get("updatedAt", datetime.utcnow()).isoformat(),
    }


# ─── Routes ──────────────────────────────────────────────────────────────────

@router.post("/add-user")
async def add_user(req: AddUserRequest, admin: dict = Depends(get_admin_user)):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    if req.role not in ["admin", "user"]:
        raise HTTPException(status_code=400, detail='Invalid role. Must be "admin" or "user"')

    if user_collection.find_one({"email": req.email}):
        raise HTTPException(status_code=400, detail="User already exists")

    now = datetime.utcnow()
    doc = {
        "email": req.email,
        "role": req.role,
        "addedBy": admin.get("email"),
        "isActive": True,
        "createdAt": now,
        "updatedAt": now,
    }
    result = user_collection.insert_one(doc)
    doc["_id"] = result.inserted_id

    return {"message": "User added successfully", "user": _serialize_user(doc)}


@router.get("/users")
async def get_all_users(admin: dict = Depends(get_admin_user)):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    users = list(user_collection.find({}).sort("createdAt", -1))
    return {
        "message": "Users retrieved successfully",
        "count": len(users),
        "users": [_serialize_user(u) for u in users],
    }


@router.delete("/users/{user_id}")
async def delete_user(user_id: str, admin: dict = Depends(get_admin_user)):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user ID")

    user = user_collection.find_one({"_id": oid})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user["email"] in PRIMARY_ADMINS:
        raise HTTPException(status_code=403, detail="Cannot delete primary admin accounts")

    user_collection.delete_one({"_id": oid})
    return {"message": "User deleted successfully", "deletedUser": {"id": user_id, "email": user["email"]}}


@router.put("/users/{user_id}/role")
async def update_user_role(user_id: str, req: UpdateRoleRequest, admin: dict = Depends(get_admin_user)):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")
    if req.role not in ["admin", "user"]:
        raise HTTPException(status_code=400, detail='Invalid role. Must be "admin" or "user"')

    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user ID")

    user = user_collection.find_one({"_id": oid})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user["email"] in PRIMARY_ADMINS:
        raise HTTPException(status_code=403, detail="Cannot change role of primary admin accounts")

    now = datetime.utcnow()
    user_collection.update_one({"_id": oid}, {"$set": {"role": req.role, "updatedAt": now}})
    return {"message": "User role updated successfully", "user": {"id": user_id, "email": user["email"], "role": req.role}}


@router.put("/users/{user_id}/toggle-status")
async def toggle_user_status(user_id: str, admin: dict = Depends(get_admin_user)):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user ID")

    user = user_collection.find_one({"_id": oid})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user["email"] in PRIMARY_ADMINS:
        raise HTTPException(status_code=403, detail="Cannot deactivate primary admin accounts")

    new_status = not user.get("isActive", True)
    now = datetime.utcnow()
    user_collection.update_one({"_id": oid}, {"$set": {"isActive": new_status, "updatedAt": now}})
    action = "activated" if new_status else "deactivated"
    return {"message": f"User {action} successfully", "user": {"id": user_id, "email": user["email"], "isActive": new_status}}
