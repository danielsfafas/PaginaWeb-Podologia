"""
Expedientes cl?nicos: pacientes, historias adultas y encuentros por cita.
Registrado desde server.py v?a register_clinical_routes().
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

CLINICAL_ATTACHMENTS_DIR = Path(
    os.environ.get("CLINICAL_ATTACHMENTS_DIR", "/app/clinical-attachments")
).resolve()

INTAKE_SCHEMA_VERSION = 2
INTAKE_ALTERATION_ZONES = frozenset({"dermal", "ungueal", "digital"})

# Conexi?n Mongo; se asigna en register_clinical_routes() desde server.py
db: Any = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _phone_digits_10(raw: str) -> str:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    if len(digits) < 10:
        return ""
    return digits[-10:]


def _name_tokens(name: str) -> set[str]:
    return {t.lower() for t in re.split(r"\s+", str(name or "").strip()) if len(t) >= 2}


def _name_similarity_score(a: str, b: str) -> float:
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return (inter / union) * 40.0 if union else 0.0


def _today_ymd() -> str:
    return date.today().isoformat()


async def _next_clinical_folio() -> str:
    if db is None:
        raise RuntimeError("clinical_records.db no inicializado; llame register_clinical_routes()")
    await db.clinical_counters.update_one(
        {"_id": "intake_folio"},
        {"$inc": {"seq": 1}},
        upsert=True,
    )
    doc = await db.clinical_counters.find_one({"_id": "intake_folio"})
    seq = int((doc or {}).get("seq") or 1)
    year = datetime.now(timezone.utc).year
    return f"HC-{year}-{seq:05d}"


async def _next_encounter_folio() -> str:
    if db is None:
        raise RuntimeError("clinical_records.db no inicializado; llame register_clinical_routes()")
    await db.clinical_counters.update_one(
        {"_id": "encounter_folio"},
        {"$inc": {"seq": 1}},
        upsert=True,
    )
    doc = await db.clinical_counters.find_one({"_id": "encounter_folio"})
    seq = int((doc or {}).get("seq") or 1)
    year = datetime.now(timezone.utc).year
    return f"NE-{year}-{seq:05d}"


def _normalize_encounter_date(value: str | None) -> str:
    raw = str(value or "").strip()[:10]
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        return raw
    return _today_ymd()


def _intake_with_header(folio: str, form_date: str | None = None) -> dict:
    return {
        "schema_version": INTAKE_SCHEMA_VERSION,
        "header": {
            "folio": folio,
            "form_date": form_date or _today_ymd(),
            "clinic_address": "",
        },
    }


async def _ensure_intake_header_on_record(rec: dict) -> dict:
    """Asigna folio y fecha de hoy si faltan (expedientes antiguos)."""
    intake = dict(rec.get("intake_adult") or {})
    intake.setdefault("schema_version", INTAKE_SCHEMA_VERSION)
    header = dict(intake.get("header") or {})
    changed = False
    if not str(header.get("folio") or "").strip():
        header["folio"] = await _next_clinical_folio()
        changed = True
    if not str(header.get("form_date") or "").strip():
        header["form_date"] = _today_ymd()
        changed = True
    intake["header"] = header
    if changed:
        await db.patient_records.update_one(
            {"id": rec["id"]},
            {"$set": {"intake_adult": intake, "updated_at": _now_iso()}},
        )
        rec = {**rec, "intake_adult": intake}
    return rec


def _empty_intake_adult() -> dict:
    return {"schema_version": INTAKE_SCHEMA_VERSION}


def _default_consent() -> dict:
    return {
        "patient_signature_name": "",
        "podiatrist_name": "",
        "podiatrist_license": "",
        "signed_at": "",
        "authorized": False,
        "clinical_photos_consent": "",
    }


# --- Pydantic models ---


class PatientCreate(BaseModel):
    full_name: str = Field(..., min_length=3, max_length=240)
    birth_date: str = ""
    sex: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    emergency_contact: str = ""
    occupation: str = ""
    notes: str = ""


class PatientUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=3, max_length=240)
    birth_date: Optional[str] = None
    sex: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    emergency_contact: Optional[str] = None
    occupation: Optional[str] = None
    notes: Optional[str] = None


class PatientResponse(BaseModel):
    id: str
    full_name: str
    birth_date: str = ""
    sex: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    emergency_contact: str = ""
    occupation: str = ""
    notes: str = ""
    phone_digits_10: str = ""
    created_at: str
    updated_at: str


class PatientRecordResponse(BaseModel):
    id: str
    patient_id: str
    status: str
    intake_adult: dict = Field(default_factory=dict)
    consent: dict = Field(default_factory=dict)
    created_at: str
    updated_at: str
    patient: Optional[PatientResponse] = None


class PatientRecordPatch(BaseModel):
    status: Optional[str] = None
    intake_adult: Optional[dict] = None
    consent: Optional[dict] = None


class EncounterCreate(BaseModel):
    appointment_id: Optional[str] = None
    encounter_type: str = "follow_up"
    podiatric_eval: dict = Field(default_factory=dict)
    encounter_date: Optional[str] = None
    chief_complaint: str = ""
    clinical_notes: str = ""
    diagnosis: str = ""
    treatment_plan: str = ""
    status: str = "draft"


class AttachmentCaptionUpdate(BaseModel):
    id: str
    caption: str = Field("", max_length=240)


class EncounterPatch(BaseModel):
    podiatric_eval: Optional[dict] = None
    encounter_date: Optional[str] = None
    chief_complaint: Optional[str] = None
    clinical_notes: Optional[str] = None
    diagnosis: Optional[str] = None
    treatment_plan: Optional[str] = None
    status: Optional[str] = None
    attachment_updates: Optional[List[AttachmentCaptionUpdate]] = None


class EncounterResponse(BaseModel):
    id: str
    patient_record_id: str
    appointment_id: Optional[str] = None
    encounter_type: str
    podiatric_eval: dict = Field(default_factory=dict)
    encounter_date: str = ""
    chief_complaint: str = ""
    folio: str = ""
    clinical_notes: str = ""
    diagnosis: str = ""
    treatment_plan: str = ""
    attachments: List[dict] = Field(default_factory=list)
    status: str = "draft"
    created_at: str
    updated_at: str
    created_by: str = ""


class EvolutionNotePrintPayload(BaseModel):
    """Datos listos para generar el PDF de nota de evolucion (fuente: MongoDB)."""

    folio: str = ""
    encounter_date: str = ""
    patient_name: str = ""
    chief_complaint: str = ""
    procedure: str = ""
    diagnosis: str = ""
    indications: str = ""
    clinic_name: str = "PodoclinicAM"
    clinic_address: str = ""
    clinic_phone: str = ""
    logo_url: str = ""
    podiatrist_name: str = ""
    podiatrist_license: str = ""


RUNTIME_SETTINGS_DOC_ID = "runtime"


def _encounter_has_printable_content(enc: dict) -> bool:
    return any(
        str(enc.get(k) or "").strip()
        for k in ("chief_complaint", "clinical_notes", "diagnosis", "treatment_plan")
    )


class LinkPatientRecordBody(BaseModel):
    patient_record_id: str


class CreatePatientFromAppointmentBody(BaseModel):
    full_name: Optional[str] = None
    birth_date: Optional[str] = None
    sex: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    emergency_contact: Optional[str] = None
    link_appointment: bool = True


def register_clinical_routes(
    api_router: APIRouter,
    database: Any,
    *,
    require_admin: Callable,
    require_super_admin: Callable,
    normalize_upload_image_extension: Callable,
    read_validated_image_bytes: Callable,
    write_uploaded_image: Callable,
) -> None:
    """Monta rutas /admin/patients*, /admin/patient-records*, /admin/encounters*, clinical-context."""
    global db
    db = database

    @api_router.get("/health/clinical-module")
    async def clinical_module_health():
        """Diagn?stico: si responde 404, la imagen backend no incluye clinical_records.py."""
        return {
            "ok": True,
            "module": "clinical_records",
            "intake_schema_version": INTAKE_SCHEMA_VERSION,
        }

    def _ensure_attachments_dir() -> None:
        CLINICAL_ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)

    def _attachment_path(filename: str) -> Path:
        name = Path(filename).name
        if not name or name != filename:
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        base = CLINICAL_ATTACHMENTS_DIR.resolve()
        path = (CLINICAL_ATTACHMENTS_DIR / name).resolve()
        if path.parent != base or not path.is_file():
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        return path

    def _attachment_filename_from_url(url: str) -> str:
        raw = str(url or "").strip()
        marker = "/api/clinical-attachments/"
        if marker not in raw:
            return ""
        name = raw.split(marker, 1)[1].strip()
        if not name:
            return ""
        safe = Path(name).name
        return safe if safe == name else ""

    def _patient_doc_to_response(doc: dict) -> PatientResponse:
        return PatientResponse(
            id=str(doc["id"]),
            full_name=str(doc.get("full_name") or ""),
            birth_date=str(doc.get("birth_date") or ""),
            sex=str(doc.get("sex") or ""),
            phone=str(doc.get("phone") or ""),
            email=str(doc.get("email") or ""),
            address=str(doc.get("address") or ""),
            emergency_contact=str(doc.get("emergency_contact") or ""),
            occupation=str(doc.get("occupation") or ""),
            notes=str(doc.get("notes") or ""),
            phone_digits_10=str(doc.get("phone_digits_10") or ""),
            created_at=str(doc.get("created_at") or ""),
            updated_at=str(doc.get("updated_at") or ""),
        )

    async def _get_patient(patient_id: str) -> dict:
        doc = await db.patients.find_one({"id": patient_id}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Paciente no encontrado")
        return doc

    async def _get_record(record_id: str) -> dict:
        doc = await db.patient_records.find_one({"id": record_id}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Expediente no encontrado")
        return doc

    async def _ensure_encounter_folio_if_complete(enc: dict) -> dict:
        """Asigna folio NE- a encuentros completos antiguos sin folio."""
        if str(enc.get("status") or "").strip().lower() != "complete":
            return enc
        if str(enc.get("folio") or "").strip():
            return enc
        folio = await _next_encounter_folio()
        now = _now_iso()
        await db.clinical_encounters.update_one(
            {"id": enc["id"]},
            {"$set": {"folio": folio, "updated_at": now}},
        )
        return {**enc, "folio": folio, "updated_at": now}

    async def _get_encounter(encounter_id: str) -> dict:
        doc = await db.clinical_encounters.find_one({"id": encounter_id}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Encuentro no encontrado")
        if not str(doc.get("encounter_date") or "").strip():
            doc = {**doc, "encounter_date": _normalize_encounter_date(doc.get("created_at"))}
        return await _ensure_encounter_folio_if_complete(doc)

    async def _build_evolution_note_print_payload(encounter_id: str) -> dict:
        enc = await _get_encounter(encounter_id)
        if str(enc.get("encounter_type") or "").strip().lower() == "intake":
            raise HTTPException(
                status_code=400,
                detail="Este registro es historia inicial, no una nota de evolucion",
            )
        if not _encounter_has_printable_content(enc):
            raise HTTPException(
                status_code=400,
                detail=(
                    "La nota no tiene contenido guardado. "
                    "Guarde los campos en el formulario e intente imprimir de nuevo."
                ),
            )
        record = await _get_record(str(enc.get("patient_record_id") or ""))
        patient = await _get_patient(str(record.get("patient_id") or ""))
        clinic_raw = await db.clinic_info.find_one({}, {"_id": 0}) or {}
        settings_raw = (
            await db.app_settings.find_one({"id": RUNTIME_SETTINGS_DOC_ID}, {"_id": 0}) or {}
        )
        return EvolutionNotePrintPayload(
            folio=str(enc.get("folio") or "").strip(),
            encounter_date=str(enc.get("encounter_date") or "").strip(),
            patient_name=str(patient.get("full_name") or "").strip(),
            chief_complaint=str(enc.get("chief_complaint") or "").strip(),
            procedure=str(enc.get("clinical_notes") or "").strip(),
            diagnosis=str(enc.get("diagnosis") or "").strip(),
            indications=str(enc.get("treatment_plan") or "").strip(),
            clinic_name=str(clinic_raw.get("name") or "PodoclinicAM").strip(),
            clinic_address=str(clinic_raw.get("address") or "").strip(),
            clinic_phone=str(clinic_raw.get("phone") or "").strip(),
            logo_url=str(clinic_raw.get("logo_url") or "").strip(),
            podiatrist_name=str(settings_raw.get("consent_podiatrist_name") or "").strip(),
            podiatrist_license=str(
                settings_raw.get("consent_podiatrist_license") or ""
            ).strip(),
        ).model_dump()

    async def _record_response(record: dict, include_patient: bool = True) -> dict:
        record = await _ensure_intake_header_on_record(record)
        out = dict(record)
        if include_patient:
            p = await db.patients.find_one({"id": record.get("patient_id")}, {"_id": 0})
            out["patient"] = _patient_doc_to_response(p).model_dump() if p else None
        else:
            out["patient"] = None
        return out

    async def _create_patient_and_record(
        payload: PatientCreate,
        *,
        created_by: str = "",
    ) -> tuple[dict, dict]:
        now = _now_iso()
        pid = str(uuid.uuid4())
        phone_d = _phone_digits_10(payload.phone)
        patient = {
            "id": pid,
            "full_name": payload.full_name.strip(),
            "birth_date": (payload.birth_date or "").strip()[:10],
            "sex": (payload.sex or "").strip()[:32],
            "phone": (payload.phone or "").strip()[:40],
            "email": (payload.email or "").strip()[:120],
            "address": (payload.address or "").strip()[:500],
            "emergency_contact": (payload.emergency_contact or "").strip()[:240],
            "occupation": (payload.occupation or "").strip()[:120],
            "notes": (payload.notes or "").strip()[:2000],
            "phone_digits_10": phone_d,
            "created_at": now,
            "updated_at": now,
        }
        await db.patients.insert_one(patient.copy())
        rid = str(uuid.uuid4())
        folio = await _next_clinical_folio()
        record = {
            "id": rid,
            "patient_id": pid,
            "status": "draft",
            "intake_adult": _intake_with_header(folio),
            "consent": _default_consent(),
            "created_at": now,
            "updated_at": now,
            "created_by": created_by,
        }
        await db.patient_records.insert_one(record.copy())
        return patient, record

    async def _match_records_for_appointment(appt: dict, limit: int = 8) -> List[dict]:
        """Sugiere expedientes: prioriza similitud de nombre; el tel?fono compartido no desempata solo."""
        appt_phone = _phone_digits_10(str(appt.get("patient_phone") or ""))
        appt_name = str(appt.get("patient_name") or "")
        appt_age = appt.get("patient_age")
        try:
            appt_age_i = int(appt_age) if appt_age is not None else None
        except (TypeError, ValueError):
            appt_age_i = None

        candidates: List[dict] = []
        if appt_phone:
            patients = await db.patients.find(
                {"phone_digits_10": appt_phone}, {"_id": 0}
            ).to_list(20)
        else:
            patients = await db.patients.find({}, {"_id": 0}).to_list(200)

        for p in patients:
            rec = await db.patient_records.find_one({"patient_id": p["id"]}, {"_id": 0})
            if not rec:
                continue
            name_score = _name_similarity_score(appt_name, p.get("full_name", ""))
            phone_match = bool(
                appt_phone and p.get("phone_digits_10") == appt_phone
            )
            age_bonus = 0.0
            if appt_age_i is not None and p.get("birth_date"):
                try:
                    bd = datetime.strptime(str(p["birth_date"])[:10], "%Y-%m-%d").date()
                    age = (date.today() - bd).days // 365
                    if abs(age - appt_age_i) <= 2:
                        age_bonus = 10.0
                except ValueError:
                    pass
            elif appt_age_i is not None:
                age_bonus = 2.0
            phone_bonus = 25.0 if phone_match else 0.0
            total = name_score * 2.5 + phone_bonus + age_bonus
            candidates.append(
                {
                    "score": round(total, 1),
                    "name_score": round(name_score, 1),
                    "phone_match": phone_match,
                    "patient_record_id": rec["id"],
                    "patient_id": p["id"],
                    "full_name": p.get("full_name"),
                    "phone": p.get("phone"),
                    "phone_digits_10": p.get("phone_digits_10"),
                    "birth_date": p.get("birth_date"),
                    "record_status": rec.get("status"),
                }
            )
        candidates.sort(
            key=lambda x: (x["name_score"], x["score"]),
            reverse=True,
        )
        if candidates:
            best_name = candidates[0]["name_score"]
            for i, c in enumerate(candidates):
                c["recommended"] = i == 0 and (
                    best_name >= 12.0 or len(candidates) == 1
                )
        return candidates[:limit]

    async def _sync_patient_from_appointment(patient: dict, appt: dict) -> None:
        updates: Dict[str, Any] = {}
        if not patient.get("full_name") and appt.get("patient_name"):
            updates["full_name"] = str(appt["patient_name"]).strip()[:240]
        if not patient.get("phone") and appt.get("patient_phone"):
            ph = str(appt["patient_phone"]).strip()[:40]
            updates["phone"] = ph
            updates["phone_digits_10"] = _phone_digits_10(ph)
        if not patient.get("email") and appt.get("patient_email"):
            updates["email"] = str(appt["patient_email"]).strip()[:120]
        if updates:
            updates["updated_at"] = _now_iso()
            await db.patients.update_one({"id": patient["id"]}, {"$set": updates})

    @api_router.get("/admin/patients/search")
    async def search_patients(
        request: Request,
        q: str = Query("", max_length=120),
        phone: str = Query("", max_length=40),
        limit: int = Query(20, ge=1, le=50),
    ):
        await require_admin(request)
        filt: dict = {}
        phone_d = _phone_digits_10(phone)
        if phone_d:
            filt["phone_digits_10"] = phone_d
        elif q.strip():
            rx = re.escape(q.strip())
            filt["full_name"] = {"$regex": rx, "$options": "i"}
        cursor = db.patients.find(filt, {"_id": 0}).limit(limit)
        patients = await cursor.to_list(limit)
        results = []
        for p in patients:
            rec = await db.patient_records.find_one({"patient_id": p["id"]}, {"_id": 0})
            results.append(
                {
                    "patient": _patient_doc_to_response(p).model_dump(),
                    "patient_record_id": rec["id"] if rec else None,
                    "record_status": rec.get("status") if rec else None,
                }
            )
        return {"results": results}

    @api_router.get("/admin/patient-records")
    async def list_patient_records(
        request: Request,
        q: str = Query("", max_length=120),
        limit: int = Query(50, ge=1, le=100),
    ):
        await require_admin(request)
        if q.strip():
            patients = await db.patients.find(
                {"full_name": {"$regex": re.escape(q.strip()), "$options": "i"}},
                {"_id": 0},
            ).to_list(100)
            pids = [p["id"] for p in patients]
            records = await db.patient_records.find(
                {"patient_id": {"$in": pids}}, {"_id": 0}
            ).to_list(limit)
        else:
            records = (
                await db.patient_records.find({}, {"_id": 0})
                .sort("updated_at", -1)
                .to_list(limit)
            )
        out = []
        for rec in records:
            out.append(await _record_response(rec))
        return {"records": out}

    @api_router.post("/admin/patients")
    async def create_patient(request: Request, body: PatientCreate):
        user = await require_admin(request)
        patient, record = await _create_patient_and_record(
            body, created_by=str(user.get("id") or user.get("email") or "")
        )
        return {
            "patient": _patient_doc_to_response(patient).model_dump(),
            "patient_record": await _record_response(record),
        }

    @api_router.get("/admin/patient-records/{record_id}")
    async def get_patient_record(record_id: str, request: Request):
        await require_admin(request)
        rec = await _get_record(record_id)
        encounters = (
            await db.clinical_encounters.find(
                {"patient_record_id": record_id}, {"_id": 0}
            )
            .sort("created_at", -1)
            .to_list(100)
        )
        return {
            "record": await _record_response(rec),
            "encounters": encounters,
        }

    @api_router.patch("/admin/patient-records/{record_id}")
    async def patch_patient_record(
        record_id: str, body: PatientRecordPatch, request: Request
    ):
        await require_admin(request)
        rec = await _get_record(record_id)
        updates: dict = {"updated_at": _now_iso()}
        if body.status is not None:
            st = str(body.status).strip().lower()
            if st not in ("draft", "complete", "archived"):
                raise HTTPException(status_code=400, detail="Estado de expediente inv?lido")
            updates["status"] = st
        if body.intake_adult is not None:
            intake = dict(body.intake_adult)
            intake.setdefault("schema_version", INTAKE_SCHEMA_VERSION)
            updates["intake_adult"] = intake
        if body.consent is not None:
            updates["consent"] = body.consent
        await db.patient_records.update_one({"id": record_id}, {"$set": updates})
        rec = await _get_record(record_id)
        return await _record_response(rec)

    @api_router.delete("/admin/patient-records/{record_id}")
    async def delete_patient_record(record_id: str, request: Request):
        """Solo super_admin: hard delete de expediente, paciente, encounters y adjuntos."""
        await require_super_admin(request)
        rec = await _get_record(record_id)
        patient_id = str(rec.get("patient_id") or "").strip()
        if not patient_id:
            raise HTTPException(status_code=400, detail="Expediente sin paciente asociado")

        attachment_names: set[str] = set()
        intake = dict(rec.get("intake_adult") or {})
        podiatric = dict(intake.get("podiatric") or {})
        alterations = dict(podiatric.get("alterations") or {})
        for zone in INTAKE_ALTERATION_ZONES:
            block = alterations.get(zone)
            if not isinstance(block, dict):
                continue
            photo = block.get("photo")
            if not isinstance(photo, dict):
                continue
            fname = _attachment_filename_from_url(str(photo.get("url") or ""))
            if fname:
                attachment_names.add(fname)

        encounters = await db.clinical_encounters.find(
            {"patient_record_id": record_id},
            {"_id": 0, "attachments": 1},
        ).to_list(500)
        for enc in encounters:
            for att in enc.get("attachments") or []:
                if not isinstance(att, dict):
                    continue
                fname = _attachment_filename_from_url(str(att.get("url") or ""))
                if fname:
                    attachment_names.add(fname)

        deleted_files = 0
        for fname in attachment_names:
            path = CLINICAL_ATTACHMENTS_DIR / fname
            try:
                base = CLINICAL_ATTACHMENTS_DIR.resolve()
                rpath = path.resolve()
                if rpath.parent != base:
                    continue
                if rpath.exists() and rpath.is_file():
                    rpath.unlink()
                    deleted_files += 1
            except Exception:
                logger.warning("No se pudo borrar adjunto clínico: %s", fname)

        enc_res = await db.clinical_encounters.delete_many({"patient_record_id": record_id})
        record_res = await db.patient_records.delete_one({"id": record_id})
        patient_res = await db.patients.delete_one({"id": patient_id})
        unlink_res = await db.appointments.update_many(
            {"patient_record_id": record_id},
            {
                "$unset": {
                    "patient_record_id": "",
                    "patient_record_linked_at": "",
                    "patient_record_linked_by": "",
                }
            },
        )
        return {
            "ok": True,
            "record_id": record_id,
            "patient_id": patient_id,
            "deleted": {
                "patient": int(patient_res.deleted_count),
                "record": int(record_res.deleted_count),
                "encounters": int(enc_res.deleted_count),
                "attachments": int(deleted_files),
            },
            "unlinked_appointments": int(unlink_res.modified_count),
        }

    @api_router.post("/admin/patient-records/{record_id}/intake-attachments")
    async def upload_intake_alteration_photo(
        record_id: str,
        request: Request,
        file: UploadFile = File(...),
        zone: str = Query(..., description="dermal | ungueal | digital"),
    ):
        """Upload alteration photo for clinical intake (podiatric step)."""
        user = await require_admin(request)
        zone_norm = str(zone or "").strip().lower()
        if zone_norm not in INTAKE_ALTERATION_ZONES:
            raise HTTPException(
                status_code=400,
                detail="Zona invalida (use dermal, ungueal o digital)",
            )
        rec = await _get_record(record_id)
        ext = normalize_upload_image_extension(file.filename, file.content_type)
        data = await read_validated_image_bytes(file)
        _ensure_attachments_dir()
        stored = f"rec_{record_id[:8]}_{zone_norm}_{uuid.uuid4().hex[:10]}.{ext}"
        dest = CLINICAL_ATTACHMENTS_DIR / stored
        write_uploaded_image(dest, data)
        att = {
            "id": str(uuid.uuid4()),
            "url": f"/api/clinical-attachments/{stored}",
            "uploaded_at": _now_iso(),
            "uploaded_by": str(user.get("email") or user.get("id") or ""),
        }
        intake = dict(rec.get("intake_adult") or {})
        intake.setdefault("schema_version", INTAKE_SCHEMA_VERSION)
        podiatric = dict(intake.get("podiatric") or {})
        alterations = dict(podiatric.get("alterations") or {})
        prev = alterations.get(zone_norm)
        if isinstance(prev, dict):
            entry = dict(prev)
        else:
            entry = {"description": str(prev or "").strip(), "photo": None}
        entry["photo"] = att
        alterations[zone_norm] = entry
        podiatric["alterations"] = alterations
        intake["podiatric"] = podiatric
        await db.patient_records.update_one(
            {"id": record_id},
            {"$set": {"intake_adult": intake, "updated_at": _now_iso()}},
        )
        return att

    @api_router.patch("/admin/patients/{patient_id}")
    async def patch_patient(patient_id: str, body: PatientUpdate, request: Request):
        await require_admin(request)
        await _get_patient(patient_id)
        raw = body.model_dump(exclude_unset=True)
        if not raw:
            raise HTTPException(status_code=400, detail="Sin cambios")
        updates = {k: v for k, v in raw.items() if v is not None}
        if "full_name" in updates:
            updates["full_name"] = str(updates["full_name"]).strip()[:240]
        if "phone" in updates:
            updates["phone"] = str(updates["phone"]).strip()[:40]
            updates["phone_digits_10"] = _phone_digits_10(updates["phone"])
        updates["updated_at"] = _now_iso()
        await db.patients.update_one({"id": patient_id}, {"$set": updates})
        doc = await _get_patient(patient_id)
        return _patient_doc_to_response(doc)

    @api_router.post("/admin/patient-records/{record_id}/encounters")
    async def create_encounter(
        record_id: str, body: EncounterCreate, request: Request
    ):
        user = await require_admin(request)
        await _get_record(record_id)
        if body.appointment_id:
            existing = await db.clinical_encounters.find_one(
                {
                    "patient_record_id": record_id,
                    "appointment_id": body.appointment_id,
                },
                {"_id": 0},
            )
            if existing:
                return existing
        now = _now_iso()
        enc_type = str(body.encounter_type or "follow_up").strip().lower()
        if enc_type not in ("intake", "follow_up"):
            enc_type = "follow_up"
        st = str(body.status or "draft").strip().lower()
        if st not in ("draft", "complete"):
            st = "draft"
        folio = ""
        if st == "complete":
            folio = await _next_encounter_folio()
        enc = {
            "id": str(uuid.uuid4()),
            "patient_record_id": record_id,
            "appointment_id": body.appointment_id or None,
            "encounter_type": enc_type,
            "podiatric_eval": body.podiatric_eval or {},
            "encounter_date": _normalize_encounter_date(body.encounter_date),
            "chief_complaint": (body.chief_complaint or "").strip()[:500],
            "folio": folio,
            "clinical_notes": (body.clinical_notes or "").strip()[:8000],
            "diagnosis": (body.diagnosis or "").strip()[:4000],
            "treatment_plan": (body.treatment_plan or "").strip()[:4000],
            "attachments": [],
            "status": st,
            "created_at": now,
            "updated_at": now,
            "created_by": str(user.get("id") or user.get("email") or ""),
        }
        await db.clinical_encounters.insert_one(enc.copy())
        return enc

    @api_router.get("/admin/encounters/{encounter_id}")
    async def get_encounter(encounter_id: str, request: Request):
        await require_admin(request)
        return await _get_encounter(encounter_id)

    @api_router.get("/admin/encounters/{encounter_id}/evolution-note-print")
    async def get_encounter_evolution_note_print(encounter_id: str, request: Request):
        """Payload de impresion leido desde MongoDB (fuente de verdad para el PDF)."""
        await require_admin(request)
        return await _build_evolution_note_print_payload(encounter_id)

    @api_router.patch("/admin/encounters/{encounter_id}")
    async def patch_encounter(
        encounter_id: str, body: EncounterPatch, request: Request
    ):
        await require_admin(request)
        enc = await _get_encounter(encounter_id)
        raw = body.model_dump(exclude_unset=True)
        att_updates = raw.pop("attachment_updates", None)
        updates = dict(raw)
        if att_updates is not None:
            by_id = {
                str(u.get("id") or ""): str(u.get("caption") or "").strip()[:240]
                for u in att_updates
            }
            next_attachments = []
            for att in enc.get("attachments") or []:
                row = dict(att)
                aid = str(row.get("id") or "")
                if aid in by_id:
                    row["caption"] = by_id[aid]
                next_attachments.append(row)
            updates["attachments"] = next_attachments
        if not updates:
            raise HTTPException(status_code=400, detail="Sin cambios")
        if "status" in updates:
            st = str(updates["status"]).strip().lower()
            if st not in ("draft", "complete"):
                raise HTTPException(status_code=400, detail="Estado de cita inv?lido")
            updates["status"] = st
        if "encounter_date" in updates and updates["encounter_date"] is not None:
            updates["encounter_date"] = _normalize_encounter_date(updates["encounter_date"])
        if "chief_complaint" in updates and updates["chief_complaint"] is not None:
            updates["chief_complaint"] = str(updates["chief_complaint"]).strip()[:500]
        for text_key in ("clinical_notes", "diagnosis", "treatment_plan"):
            if text_key in updates and updates[text_key] is not None:
                updates[text_key] = str(updates[text_key]).strip()
        final_status = str(updates.get("status") or enc.get("status") or "draft").strip().lower()
        if final_status == "complete" and not str(updates.get("folio") or enc.get("folio") or "").strip():
            updates["folio"] = await _next_encounter_folio()
        updates["updated_at"] = _now_iso()
        await db.clinical_encounters.update_one({"id": encounter_id}, {"$set": updates})
        return await _get_encounter(encounter_id)

    @api_router.post("/admin/encounters/{encounter_id}/attachments")
    async def upload_encounter_attachment(
        encounter_id: str,
        request: Request,
        file: UploadFile = File(...),
        caption: str = Query("", max_length=240),
    ):
        user = await require_admin(request)
        enc = await _get_encounter(encounter_id)
        ext = normalize_upload_image_extension(file.filename, file.content_type)
        data = await read_validated_image_bytes(file)
        _ensure_attachments_dir()
        stored = f"enc_{encounter_id[:8]}_{uuid.uuid4().hex[:12]}.{ext}"
        dest = CLINICAL_ATTACHMENTS_DIR / stored
        write_uploaded_image(dest, data)
        att = {
            "id": str(uuid.uuid4()),
            "url": f"/api/clinical-attachments/{stored}",
            "caption": caption.strip()[:240],
            "uploaded_at": _now_iso(),
            "uploaded_by": str(user.get("email") or user.get("id") or ""),
        }
        attachments = list(enc.get("attachments") or [])
        attachments.append(att)
        await db.clinical_encounters.update_one(
            {"id": encounter_id},
            {"$set": {"attachments": attachments, "updated_at": _now_iso()}},
        )
        return att

    @api_router.get("/clinical-attachments/{filename}")
    async def serve_clinical_attachment(filename: str):
        path = _attachment_path(filename)
        return FileResponse(path)

    @api_router.get("/admin/patients/match-for-appointment/{appointment_id}")
    async def match_for_appointment(appointment_id: str, request: Request):
        await require_admin(request)
        appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        if not appt:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        matches = await _match_records_for_appointment(appt)
        return {"appointment_id": appointment_id, "matches": matches}

    @api_router.get("/admin/appointments/{appointment_id}/clinical-context")
    async def appointment_clinical_context(appointment_id: str, request: Request):
        await require_admin(request)
        appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        if not appt:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        record_id = appt.get("patient_record_id")
        record = None
        encounter = None
        if record_id:
            record = await db.patient_records.find_one({"id": record_id}, {"_id": 0})
            encounter = await db.clinical_encounters.find_one(
                {"appointment_id": appointment_id, "patient_record_id": record_id},
                {"_id": 0},
            )
        matches = await _match_records_for_appointment(appt)
        same_phone_count = sum(1 for m in matches if m.get("phone_match"))
        return {
            "appointment": appt,
            "appointment_patient_name": str(appt.get("patient_name") or "").strip(),
            "patient_record_id": record_id,
            "patient_record": await _record_response(record) if record else None,
            "encounter": encounter,
            "matches": matches,
            "same_phone_expediente_count": same_phone_count,
        }

    @api_router.patch("/admin/appointments/{appointment_id}/link-patient-record")
    async def link_patient_record(
        appointment_id: str, body: LinkPatientRecordBody, request: Request
    ):
        user = await require_admin(request)
        appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        if not appt:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        rec = await _get_record(body.patient_record_id)
        patient = await _get_patient(rec["patient_id"])
        await _sync_patient_from_appointment(patient, appt)
        now = _now_iso()
        await db.appointments.update_one(
            {"id": appointment_id},
            {
                "$set": {
                    "patient_record_id": body.patient_record_id,
                    "patient_record_linked_at": now,
                    "patient_record_linked_by": str(
                        user.get("email") or user.get("id") or ""
                    ),
                }
            },
        )
        updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        return {
            "appointment": updated,
            "patient_record": await _record_response(rec),
        }

    @api_router.delete("/admin/appointments/{appointment_id}/link-patient-record")
    async def unlink_patient_record(appointment_id: str, request: Request):
        await require_admin(request)
        appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        if not appt:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        if not appt.get("patient_record_id"):
            raise HTTPException(
                status_code=400, detail="La cita no tiene expediente vinculado"
            )
        await db.appointments.update_one(
            {"id": appointment_id},
            {
                "$unset": {
                    "patient_record_id": "",
                    "patient_record_linked_at": "",
                    "patient_record_linked_by": "",
                }
            },
        )
        updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        matches = await _match_records_for_appointment(updated)
        same_phone_count = sum(1 for m in matches if m.get("phone_match"))
        return {
            "appointment": updated,
            "matches": matches,
            "same_phone_expediente_count": same_phone_count,
        }

    @api_router.post("/admin/appointments/{appointment_id}/create-patient-record")
    async def create_patient_from_appointment(
        appointment_id: str,
        body: CreatePatientFromAppointmentBody,
        request: Request,
    ):
        user = await require_admin(request)
        appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        if not appt:
            raise HTTPException(status_code=404, detail="Cita no encontrada")
        name = (body.full_name or appt.get("patient_name") or "").strip()
        if len(name) < 3:
            raise HTTPException(
                status_code=400,
                detail="Indica el nombre completo del paciente (m?nimo 3 caracteres).",
            )
        phone = (body.phone or appt.get("patient_phone") or "").strip()
        payload = PatientCreate(
            full_name=name,
            birth_date=(body.birth_date or "").strip(),
            sex=(body.sex or "").strip(),
            phone=phone,
            email=(body.email or appt.get("patient_email") or "").strip(),
            address=(body.address or "").strip(),
            emergency_contact=(body.emergency_contact or "").strip(),
        )
        patient, record = await _create_patient_and_record(
            payload, created_by=str(user.get("id") or user.get("email") or "")
        )
        if body.link_appointment:
            now = _now_iso()
            await db.appointments.update_one(
                {"id": appointment_id},
                {
                    "$set": {
                        "patient_record_id": record["id"],
                        "patient_record_linked_at": now,
                        "patient_record_linked_by": str(
                            user.get("email") or user.get("id") or ""
                        ),
                    }
                },
            )
        appt_updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
        prior = await _match_records_for_appointment(appt)
        same_phone_prior = [
            m for m in prior if m.get("phone_match") and m.get("patient_record_id") != record["id"]
        ]
        warning = None
        if same_phone_prior:
            names = ", ".join(
                str(m.get("full_name") or "")[:40] for m in same_phone_prior[:3]
            )
            warning = (
                f"Ya existen {len(same_phone_prior)} expediente(s) con este telefono"
                f" ({names}). Confirme que el paciente ?{name}? es distinto."
            )
        return {
            "patient": _patient_doc_to_response(patient).model_dump(),
            "patient_record": await _record_response(record),
            "appointment": appt_updated,
            "warning": warning,
        }

    logger.info(
        "Rutas clinicas registradas (expedientes): "
        "/api/health/clinical-module, "
        "/api/admin/appointments/{id}/clinical-context, "
        "/api/admin/appointments/{id}/create-patient-record, "
        "DELETE .../link-patient-record"
    )


async def reset_all_clinical_data() -> Dict[str, Any]:
    """
    Borra pacientes, expedientes, citas cl?nicas (encounters), contadores de folio y archivos adjuntos.
    Desvincula expedientes de las citas de agenda (no borra citas).
    """
    if db is None:
        raise RuntimeError("clinical_records.db no inicializado; llame register_clinical_routes()")

    files_deleted = 0
    try:
        CLINICAL_ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
        for entry in CLINICAL_ATTACHMENTS_DIR.iterdir():
            if entry.is_file():
                entry.unlink(missing_ok=True)
                files_deleted += 1
    except OSError as ex:
        logger.warning("reset cl?nico: error borrando adjuntos: %s", ex)

    r_patients = await db.patients.delete_many({})
    r_records = await db.patient_records.delete_many({})
    r_encounters = await db.clinical_encounters.delete_many({})
    r_counters = await db.clinical_counters.delete_many({})
    r_appt = await db.appointments.update_many(
        {
            "$or": [
                {"patient_record_id": {"$exists": True, "$nin": [None, ""]}},
                {"patient_record_linked_at": {"$exists": True}},
                {"patient_record_linked_by": {"$exists": True}},
            ]
        },
        {
            "$unset": {
                "patient_record_id": "",
                "patient_record_linked_at": "",
                "patient_record_linked_by": "",
            }
        },
    )

    return {
        "ok": True,
        "patients_deleted": int(r_patients.deleted_count),
        "patient_records_deleted": int(r_records.deleted_count),
        "clinical_encounters_deleted": int(r_encounters.deleted_count),
        "clinical_counters_deleted": int(r_counters.deleted_count),
        "appointments_unlinked": int(r_appt.modified_count),
        "attachment_files_deleted": files_deleted,
        "appointments_note": (
            "Las citas de la agenda no se eliminan; solo se quit? el v?nculo con expedientes. "
            "Los folios de historia cl?nica volver?n a iniciar en HC-{a?o}-00001 "
            "y los de notas de evoluci?n en NE-{a?o}-00001."
        ),
    }


async def ensure_clinical_indexes(db: Any) -> None:
    await db.patients.create_index("id", unique=True)
    await db.patients.create_index("phone_digits_10")
    await db.patient_records.create_index("id", unique=True)
    await db.patient_records.create_index("patient_id", unique=True)
    await db.clinical_encounters.create_index("id", unique=True)
    await db.clinical_encounters.create_index("patient_record_id")
    await db.clinical_encounters.create_index(
        [("patient_record_id", 1), ("appointment_id", 1)]
    )
    await db.appointments.create_index("patient_record_id", sparse=True)
    # clinical_counters usa _id como clave (ej. intake_folio); MongoDB ya indexa _id de forma ?nica.


def ensure_clinical_attachments_dir() -> None:
    CLINICAL_ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
