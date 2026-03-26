from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr
from jose import JWTError
from pymongo.errors import PyMongoError

from app.db import user_collection
from app.core.security import generate_otp, store_otp, verify_otp, create_token, decode_token
from app.core.email import send_otp_email

router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer_scheme = HTTPBearer()

PRIMARY_ADMINS = ["madhan@zeoncharging.com", "techcrivo@gmail.com"]


# ─── Schemas ─────────────────────────────────────────────────────────────────

class EmailRequest(BaseModel):
    email: EmailStr

class OTPVerifyRequest(BaseModel):
    email: EmailStr
    otp: str


# ─── Dependency: get current user from JWT ───────────────────────────────────

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    try:
        payload = decode_token(credentials.credentials)
        return payload
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token. Please login again.")


def get_admin_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    try:
        payload = decode_token(credentials.credentials)
        user = user_collection.find_one({"email": payload.get("email")})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Access denied. Admin only.")
        if not user.get("isActive", True):
            raise HTTPException(status_code=403, detail="Account is inactive")
        return user
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


# ─── Signup ───────────────────────────────────────────────────────────────────

@router.post("/signup/send-otp")
async def signup_send_otp(req: EmailRequest):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    try:
        existing = user_collection.find_one({"email": req.email})
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"Database error: {str(e)}")
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")

    otp = generate_otp()
    store_otp(req.email, otp)
    result = await send_otp_email(req.email, otp)

    if not result["success"]:
        raise HTTPException(status_code=500, detail=f"Failed to send OTP email: {result.get('error')}")

    return {"message": "OTP sent successfully to your email", "email": req.email}


@router.post("/signup/verify-otp")
async def signup_verify_otp(req: OTPVerifyRequest):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    result = verify_otp(req.email, req.otp)
    if not result["valid"]:
        raise HTTPException(status_code=400, detail=result["message"])

    try:
        existing = user_collection.find_one({"email": req.email})
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"Database error: {str(e)}")
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")

    from datetime import datetime
    user_doc = {
        "email": req.email,
        "role": "user",
        "addedBy": None,
        "isActive": True,
        "createdAt": datetime.utcnow(),
        "updatedAt": datetime.utcnow(),
    }
    try:
        user_collection.insert_one(user_doc)
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"Database error: {str(e)}")

    token = create_token({"userId": str(user_doc.get("_id", "")), "email": req.email, "role": "user"})

    return {
        "message": "Signup successful",
        "token": token,
        "user": {"id": str(user_doc.get("_id", "")), "email": req.email, "role": "user"},
    }


# ─── Login ────────────────────────────────────────────────────────────────────

@router.post("/login/send-otp")
async def login_send_otp(req: EmailRequest):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    try:
        user = user_collection.find_one({"email": req.email})
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"Database error: {str(e)}")

    if not user:
        raise HTTPException(status_code=404, detail="User not found. Please contact administrator for access.")
    if not user.get("isActive", True):
        raise HTTPException(status_code=403, detail="Your account has been deactivated. Please contact administrator.")

    otp = generate_otp()
    store_otp(req.email, otp)
    result = await send_otp_email(req.email, otp)

    if not result["success"]:
        raise HTTPException(status_code=500, detail=f"Failed to send OTP email: {result.get('error')}")

    return {"message": "OTP sent successfully to your email", "email": req.email}


@router.post("/login/verify-otp")
async def login_verify_otp(req: OTPVerifyRequest):
    if user_collection is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    result = verify_otp(req.email, req.otp)
    if not result["valid"]:
        raise HTTPException(status_code=400, detail=result["message"])

    try:
        user = user_collection.find_one({"email": req.email})
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"Database error: {str(e)}")
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.get("isActive", True):
        raise HTTPException(status_code=403, detail="Your account has been deactivated. Please contact administrator.")

    token = create_token({"userId": str(user["_id"]), "email": user["email"], "role": user.get("role", "user")})

    return {
        "message": "Login successful",
        "token": token,
        "user": {"id": str(user["_id"]), "email": user["email"], "role": user.get("role", "user")},
    }


# ─── Profile ──────────────────────────────────────────────────────────────────

@router.get("/profile")
async def profile(current_user: dict = Depends(get_current_user)):
    return {"message": "User profile", "user": current_user}
