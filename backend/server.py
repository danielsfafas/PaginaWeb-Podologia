from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, UploadFile, File, Depends, Query
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from bson import ObjectId
import os
import logging
import uuid
import bcrypt
import jwt
import requests
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from pydantic import BaseModel, Field, EmailStr

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'podoclinic_db')]

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'default-secret-key')
JWT_ALGORITHM = "HS256"

# Object Storage Configuration
STORAGE_URL = "https://integrations.emergentagent.com/objstore/api/v1/storage"
EMERGENT_KEY = os.environ.get("EMERGENT_LLM_KEY")
APP_NAME = "podoclinicam"
storage_key = None

# Create the main app
app = FastAPI(title="PodoclinicAM API", version="1.0.0")

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# ==================== PYDANTIC MODELS ====================

class UserBase(BaseModel):
    email: EmailStr
    name: str
    role: str = "user"

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    role: str

class ProductBase(BaseModel):
    name: str
    description: str
    price: float
    category: str = "general"
    is_active: bool = True

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    category: Optional[str] = None
    is_active: Optional[bool] = None
    image_url: Optional[str] = None

class ProductResponse(BaseModel):
    id: str
    name: str
    description: str
    price: float
    category: str
    image_url: Optional[str] = None
    is_active: bool
    created_at: str

class AppointmentCreate(BaseModel):
    patient_name: str
    patient_email: EmailStr
    patient_phone: str
    date: str
    time: str
    reason: str = ""
    notes: str = ""

class AppointmentUpdate(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None

class AppointmentResponse(BaseModel):
    id: str
    patient_name: str
    patient_email: str
    patient_phone: str
    date: str
    time: str
    reason: str
    notes: str
    status: str
    created_at: str

class ReviewCreate(BaseModel):
    patient_name: str
    patient_email: EmailStr
    rating: int = Field(..., ge=1, le=5)
    comment: str

class ReviewUpdate(BaseModel):
    status: Optional[str] = None

class ReviewResponse(BaseModel):
    id: str
    patient_name: str
    rating: int
    comment: str
    status: str
    created_at: str

class ScheduleConfigBase(BaseModel):
    opening_time: str = "09:00"
    closing_time: str = "17:00"
    lunch_start: str = "14:00"
    lunch_end: str = "15:00"
    working_days: List[int] = [1, 2, 3, 4, 5]
    appointment_duration: int = 30

class CalendarExceptionCreate(BaseModel):
    date: str
    reason: str
    is_closed: bool = True

class ClinicInfo(BaseModel):
    name: str = "PodoclinicAM"
    address: str = "Imán, Miguel Hidalgo, 43998 Cd Sahagún, Hgo."
    phone: str = "+52 1 595 108 9300"
    email: str = "danielortegalozano@gmail.com"
    description: str = "Clínica especializada en podología y cuidado de los pies"

# ==================== HELPER FUNCTIONS ====================

def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))

def create_access_token(user_id: str, email: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(hours=24),
        "type": "access"
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def create_refresh_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
        "type": "refresh"
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(request: Request) -> dict:
    token = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return {
            "id": str(user["_id"]),
            "email": user["email"],
            "name": user["name"],
            "role": user["role"]
        }
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

async def require_admin(request: Request) -> dict:
    user = await get_current_user(request)
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

# Object Storage Functions
def init_storage():
    global storage_key
    if storage_key:
        return storage_key
    if not EMERGENT_KEY:
        logger.warning("EMERGENT_LLM_KEY not set, storage disabled")
        return None
    try:
        resp = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": EMERGENT_KEY}, timeout=30)
        resp.raise_for_status()
        storage_key = resp.json()["storage_key"]
        logger.info("Storage initialized successfully")
        return storage_key
    except Exception as e:
        logger.error(f"Storage init failed: {e}")
        return None

def put_object(path: str, data: bytes, content_type: str) -> dict:
    key = init_storage()
    if not key:
        raise HTTPException(status_code=500, detail="Storage not available")
    resp = requests.put(
        f"{STORAGE_URL}/objects/{path}",
        headers={"X-Storage-Key": key, "Content-Type": content_type},
        data=data,
        timeout=120
    )
    resp.raise_for_status()
    return resp.json()

def get_object(path: str) -> tuple:
    key = init_storage()
    if not key:
        raise HTTPException(status_code=500, detail="Storage not available")
    resp = requests.get(
        f"{STORAGE_URL}/objects/{path}",
        headers={"X-Storage-Key": key},
        timeout=60
    )
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream")

# ==================== AUTH ENDPOINTS ====================

@api_router.post("/auth/login")
async def login(credentials: UserLogin, response: Response):
    email = credentials.email.lower()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(credentials.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    
    user_id = str(user["_id"])
    access_token = create_access_token(user_id, email)
    refresh_token = create_refresh_token(user_id)
    
    response.set_cookie(key="access_token", value=access_token, httponly=True, secure=False, samesite="lax", max_age=86400, path="/")
    response.set_cookie(key="refresh_token", value=refresh_token, httponly=True, secure=False, samesite="lax", max_age=604800, path="/")
    
    return {"id": user_id, "email": user["email"], "name": user["name"], "role": user["role"], "token": access_token}

@api_router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"message": "Logged out successfully"}

@api_router.get("/auth/me")
async def get_me(request: Request):
    user = await get_current_user(request)
    return user

# ==================== PRODUCTS ENDPOINTS ====================

@api_router.get("/products", response_model=List[ProductResponse])
async def get_products(active_only: bool = True):
    query = {"is_active": True} if active_only else {}
    products = await db.products.find(query, {"_id": 0}).to_list(100)
    return products

@api_router.get("/products/{product_id}", response_model=ProductResponse)
async def get_product(product_id: str):
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product

@api_router.post("/admin/products", response_model=ProductResponse)
async def create_product(product: ProductCreate, request: Request):
    await require_admin(request)
    product_dict = product.model_dump()
    product_dict["id"] = str(uuid.uuid4())
    product_dict["image_url"] = None
    product_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.products.insert_one(product_dict)
    return ProductResponse(**product_dict)

@api_router.put("/admin/products/{product_id}", response_model=ProductResponse)
async def update_product(product_id: str, product: ProductUpdate, request: Request):
    await require_admin(request)
    update_data = {k: v for k, v in product.model_dump().items() if v is not None}
    if not update_data:
        raise HTTPException(status_code=400, detail="No data to update")
    result = await db.products.update_one({"id": product_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    updated = await db.products.find_one({"id": product_id}, {"_id": 0})
    return ProductResponse(**updated)

@api_router.delete("/admin/products/{product_id}")
async def delete_product(product_id: str, request: Request):
    await require_admin(request)
    result = await db.products.delete_one({"id": product_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"message": "Product deleted"}

@api_router.post("/admin/products/{product_id}/image")
async def upload_product_image(product_id: str, request: Request, file: UploadFile = File(...)):
    await require_admin(request)
    product = await db.products.find_one({"id": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    
    ext = file.filename.split(".")[-1] if "." in file.filename else "jpg"
    path = f"{APP_NAME}/products/{product_id}/{uuid.uuid4()}.{ext}"
    data = await file.read()
    content_type = file.content_type or "image/jpeg"
    
    result = put_object(path, data, content_type)
    image_url = f"/api/files/{result['path']}"
    
    await db.products.update_one({"id": product_id}, {"$set": {"image_url": image_url}})
    return {"image_url": image_url}

# ==================== APPOINTMENTS ENDPOINTS ====================

@api_router.get("/appointments", response_model=List[AppointmentResponse])
async def get_appointments(request: Request, status: Optional[str] = None):
    await require_admin(request)
    query = {}
    if status:
        query["status"] = status
    appointments = await db.appointments.find(query, {"_id": 0}).sort("date", 1).to_list(500)
    return appointments

@api_router.post("/appointments", response_model=AppointmentResponse)
async def create_appointment(appointment: AppointmentCreate):
    # Check if slot is available
    existing = await db.appointments.find_one({
        "date": appointment.date,
        "time": appointment.time,
        "status": {"$ne": "cancelled"}
    })
    if existing:
        raise HTTPException(status_code=400, detail="This time slot is already booked")
    
    # Check if date is not an exception
    exception = await db.calendar_exceptions.find_one({"date": appointment.date, "is_closed": True})
    if exception:
        raise HTTPException(status_code=400, detail=f"Clinic is closed on this date: {exception.get('reason', 'Holiday')}")
    
    appt_dict = appointment.model_dump()
    appt_dict["id"] = str(uuid.uuid4())
    appt_dict["status"] = "pending"
    appt_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.appointments.insert_one(appt_dict)
    return AppointmentResponse(**appt_dict)

@api_router.put("/admin/appointments/{appointment_id}", response_model=AppointmentResponse)
async def update_appointment(appointment_id: str, update: AppointmentUpdate, request: Request):
    await require_admin(request)
    update_data = {k: v for k, v in update.model_dump().items() if v is not None}
    result = await db.appointments.update_one({"id": appointment_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Appointment not found")
    updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    return AppointmentResponse(**updated)

@api_router.get("/available-slots")
async def get_available_slots(date: str):
    # Get schedule config
    config = await db.schedule_config.find_one({}, {"_id": 0})
    if not config:
        config = ScheduleConfigBase().model_dump()
    
    # Check if date is an exception
    exception = await db.calendar_exceptions.find_one({"date": date, "is_closed": True})
    if exception:
        return {"available": False, "reason": exception.get("reason", "Closed"), "slots": []}
    
    # Check day of week
    date_obj = datetime.strptime(date, "%Y-%m-%d")
    day_of_week = date_obj.isoweekday()
    if day_of_week not in config["working_days"]:
        return {"available": False, "reason": "Closed on this day", "slots": []}
    
    # Generate time slots
    opening = datetime.strptime(config["opening_time"], "%H:%M")
    closing = datetime.strptime(config["closing_time"], "%H:%M")
    lunch_start = datetime.strptime(config["lunch_start"], "%H:%M")
    lunch_end = datetime.strptime(config["lunch_end"], "%H:%M")
    duration = config["appointment_duration"]
    
    slots = []
    current = opening
    while current + timedelta(minutes=duration) <= closing:
        # Skip lunch break
        if lunch_start <= current < lunch_end:
            current = lunch_end
            continue
        slots.append(current.strftime("%H:%M"))
        current += timedelta(minutes=duration)
    
    # Remove booked slots
    booked = await db.appointments.find({"date": date, "status": {"$ne": "cancelled"}}, {"time": 1}).to_list(100)
    booked_times = {b["time"] for b in booked}
    available_slots = [s for s in slots if s not in booked_times]
    
    return {"available": True, "slots": available_slots}

# ==================== REVIEWS ENDPOINTS ====================

@api_router.get("/reviews", response_model=List[ReviewResponse])
async def get_reviews(approved_only: bool = True):
    query = {"status": "approved"} if approved_only else {}
    reviews = await db.reviews.find(query, {"_id": 0, "patient_email": 0}).sort("created_at", -1).to_list(100)
    return reviews

@api_router.get("/admin/reviews", response_model=List[ReviewResponse])
async def get_all_reviews(request: Request, status: Optional[str] = None):
    await require_admin(request)
    query = {}
    if status:
        query["status"] = status
    reviews = await db.reviews.find(query, {"_id": 0}).sort("created_at", -1).to_list(100)
    return reviews

@api_router.post("/reviews", response_model=ReviewResponse)
async def create_review(review: ReviewCreate):
    review_dict = review.model_dump()
    review_dict["id"] = str(uuid.uuid4())
    review_dict["status"] = "pending"
    review_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.reviews.insert_one(review_dict)
    response = ReviewResponse(
        id=review_dict["id"],
        patient_name=review_dict["patient_name"],
        rating=review_dict["rating"],
        comment=review_dict["comment"],
        status=review_dict["status"],
        created_at=review_dict["created_at"]
    )
    return response

@api_router.put("/admin/reviews/{review_id}", response_model=ReviewResponse)
async def update_review(review_id: str, update: ReviewUpdate, request: Request):
    await require_admin(request)
    update_data = {k: v for k, v in update.model_dump().items() if v is not None}
    result = await db.reviews.update_one({"id": review_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Review not found")
    updated = await db.reviews.find_one({"id": review_id}, {"_id": 0})
    return ReviewResponse(
        id=updated["id"],
        patient_name=updated["patient_name"],
        rating=updated["rating"],
        comment=updated["comment"],
        status=updated["status"],
        created_at=updated["created_at"]
    )

@api_router.delete("/admin/reviews/{review_id}")
async def delete_review(review_id: str, request: Request):
    await require_admin(request)
    result = await db.reviews.delete_one({"id": review_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Review not found")
    return {"message": "Review deleted"}

# ==================== SCHEDULE ENDPOINTS ====================

@api_router.get("/schedule")
async def get_schedule():
    config = await db.schedule_config.find_one({}, {"_id": 0})
    if not config:
        config = ScheduleConfigBase().model_dump()
    return config

@api_router.put("/admin/schedule")
async def update_schedule(config: ScheduleConfigBase, request: Request):
    await require_admin(request)
    await db.schedule_config.update_one({}, {"$set": config.model_dump()}, upsert=True)
    return config

@api_router.get("/calendar-exceptions")
async def get_calendar_exceptions():
    exceptions = await db.calendar_exceptions.find({}, {"_id": 0}).to_list(100)
    return exceptions

@api_router.post("/admin/calendar-exceptions")
async def create_calendar_exception(exception: CalendarExceptionCreate, request: Request):
    await require_admin(request)
    exc_dict = exception.model_dump()
    exc_dict["id"] = str(uuid.uuid4())
    await db.calendar_exceptions.insert_one(exc_dict)
    return exc_dict

@api_router.delete("/admin/calendar-exceptions/{exception_id}")
async def delete_calendar_exception(exception_id: str, request: Request):
    await require_admin(request)
    result = await db.calendar_exceptions.delete_one({"id": exception_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Exception not found")
    return {"message": "Exception deleted"}

# ==================== CLINIC INFO ENDPOINTS ====================

@api_router.get("/clinic-info")
async def get_clinic_info():
    info = await db.clinic_info.find_one({}, {"_id": 0})
    if not info:
        info = ClinicInfo().model_dump()
    return info

@api_router.put("/admin/clinic-info")
async def update_clinic_info(info: ClinicInfo, request: Request):
    await require_admin(request)
    await db.clinic_info.update_one({}, {"$set": info.model_dump()}, upsert=True)
    return info

# ==================== FILE SERVING ====================

@api_router.get("/files/{path:path}")
async def serve_file(path: str):
    try:
        data, content_type = get_object(path)
        return Response(content=data, media_type=content_type)
    except Exception as e:
        logger.error(f"Error serving file: {e}")
        raise HTTPException(status_code=404, detail="File not found")

# ==================== STATS ENDPOINT ====================

@api_router.get("/admin/stats")
async def get_admin_stats(request: Request):
    await require_admin(request)
    
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    total_appointments = await db.appointments.count_documents({})
    pending_appointments = await db.appointments.count_documents({"status": "pending"})
    today_appointments = await db.appointments.count_documents({"date": today})
    
    total_products = await db.products.count_documents({})
    active_products = await db.products.count_documents({"is_active": True})
    
    total_reviews = await db.reviews.count_documents({})
    pending_reviews = await db.reviews.count_documents({"status": "pending"})
    
    # Average rating
    pipeline = [
        {"$match": {"status": "approved"}},
        {"$group": {"_id": None, "avg_rating": {"$avg": "$rating"}}}
    ]
    rating_result = await db.reviews.aggregate(pipeline).to_list(1)
    avg_rating = rating_result[0]["avg_rating"] if rating_result else 0
    
    return {
        "appointments": {
            "total": total_appointments,
            "pending": pending_appointments,
            "today": today_appointments
        },
        "products": {
            "total": total_products,
            "active": active_products
        },
        "reviews": {
            "total": total_reviews,
            "pending": pending_reviews,
            "avg_rating": round(avg_rating, 1) if avg_rating else 0
        }
    }

# ==================== ROOT ENDPOINT ====================

@api_router.get("/")
async def root():
    return {"message": "PodoclinicAM API", "version": "1.0.0"}

# Include the router in the main app
app.include_router(api_router)

# CORS Configuration
frontend_url = os.environ.get("FRONTEND_URL", "http://localhost:3000")
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=[frontend_url, "http://localhost:3000", "*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== STARTUP EVENTS ====================

@app.on_event("startup")
async def startup():
    # Create indexes
    await db.users.create_index("email", unique=True)
    await db.products.create_index("id", unique=True)
    await db.appointments.create_index("id", unique=True)
    await db.reviews.create_index("id", unique=True)
    
    # Seed admin user
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@podoclinicam.com")
    admin_password = os.environ.get("ADMIN_PASSWORD", "admin123")
    
    existing = await db.users.find_one({"email": admin_email})
    if existing is None:
        hashed = hash_password(admin_password)
        await db.users.insert_one({
            "email": admin_email,
            "password_hash": hashed,
            "name": "Administrador",
            "role": "admin",
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        logger.info(f"Admin user created: {admin_email}")
    elif not verify_password(admin_password, existing["password_hash"]):
        await db.users.update_one(
            {"email": admin_email},
            {"$set": {"password_hash": hash_password(admin_password)}}
        )
        logger.info("Admin password updated")
    
    # Seed default schedule
    schedule_exists = await db.schedule_config.find_one({})
    if not schedule_exists:
        default_schedule = ScheduleConfigBase().model_dump()
        await db.schedule_config.insert_one(default_schedule)
        logger.info("Default schedule created")
    
    # Seed clinic info
    clinic_exists = await db.clinic_info.find_one({})
    if not clinic_exists:
        await db.clinic_info.insert_one(ClinicInfo().model_dump())
        logger.info("Default clinic info created")
    
    # Initialize storage
    init_storage()
    
    # Write test credentials
    try:
        os.makedirs("/app/memory", exist_ok=True)
        with open("/app/memory/test_credentials.md", "w") as f:
            f.write(f"# Test Credentials\n\n")
            f.write(f"## Admin\n")
            f.write(f"- Email: {admin_email}\n")
            f.write(f"- Password: {admin_password}\n")
            f.write(f"- Role: admin\n\n")
            f.write(f"## Auth Endpoints\n")
            f.write(f"- POST /api/auth/login\n")
            f.write(f"- POST /api/auth/logout\n")
            f.write(f"- GET /api/auth/me\n")
    except Exception as e:
        logger.warning(f"Could not write test credentials: {e}")

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
