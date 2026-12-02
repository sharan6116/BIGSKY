"""FastAPI backend application for BIGSKY AI DATA CONTAINER."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import logging
import mimetypes
import os
import re
from typing import Optional
from urllib.parse import quote
import uuid

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from auth import (
    create_access_token,
    get_current_auth,
    get_current_user,
    hash_password,
    revoke_token,
    verify_password,
)
from database import get_db, init_db, log_activity
from models import (
    ActivityItem,
    AuthResponse,
    DashboardStatsResponse,
    FileListResponse,
    FileMetadataResponse,
    FileRecord,
    FileTypeDistributionItem,
    FileUploadResponse,
    LoginRequest,
    MessageResponse,
    PasswordChangeRequest,
    SignupRequest,
    UserPublic,
)
from storage import storage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("bigsky.api")

DEFAULT_QUOTA_BYTES = 5 * 1024 * 1024 * 1024  # 5 GB per user
USER_STORAGE_QUOTA_BYTES = int(os.getenv("USER_STORAGE_QUOTA_BYTES", str(DEFAULT_QUOTA_BYTES)))
MAX_FILE_SIZE_BYTES = int(os.getenv("MAX_FILE_SIZE_BYTES", str(500 * 1024 * 1024)))  # 500 MB per file

EXTRA_MIME_TYPES = {
    ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".md": "text/markdown",
    ".json": "application/json",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".mp4": "video/mp4",
    ".zip": "application/zip",
    ".log": "text/plain",
}

PREVIEWABLE_MIME_PREFIXES = ("image/", "text/", "video/", "audio/")
PREVIEWABLE_EXACT_MIMES = {
    "application/pdf",
    "application/json",
    "application/xml",
    "application/javascript",
}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def sanitize_filename(filename: str) -> str:
    """Sanitize a filename for safe MinIO object key construction."""
    base = os.path.basename(filename or "unnamed_file").strip()
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    return cleaned[:180] or "unnamed_file"


def detect_mime_type(filename: str, provided_type: Optional[str]) -> str:
    """Determine accurate MIME type from filename extension and upload content type."""
    ext = os.path.splitext(filename.lower())[1]
    if ext in EXTRA_MIME_TYPES:
        return EXTRA_MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(filename)
    if provided_type and provided_type != "application/octet-stream":
        return provided_type
    return guessed or provided_type or "application/octet-stream"


def categorize_file(mime_type: str, filename: str) -> str:
    """Map MIME type and extension to a human-readable storage category."""
    ext = os.path.splitext(filename.lower())[1]
    lower_mime = (mime_type or "").lower()

    if lower_mime.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}:
        return "Images"
    if ext in {".csv", ".xlsx", ".xls", ".json", ".parquet", ".tsv"} or "spreadsheet" in lower_mime:
        return "Data & Sheets"
    if ext in {".zip", ".tar", ".gz", ".rar", ".7z"} or "zip" in lower_mime or "compressed" in lower_mime:
        return "Archives"
    if lower_mime.startswith("video/") or lower_mime.startswith("audio/") or ext in {".mp4", ".mov", ".mp3", ".wav"}:
        return "Media"
    if (
        lower_mime == "application/pdf"
        or lower_mime.startswith("text/")
        or "wordprocessingml" in lower_mime
        or "presentationml" in lower_mime
        or ext in {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".ppt", ".pptx"}
    ):
        return "Documents"
    return "Other"


def is_preview_supported(mime_type: str) -> bool:
    """Return True if the browser can preview this MIME type cleanly."""
    lower = (mime_type or "").lower().split(";")[0].strip()
    return lower in PREVIEWABLE_EXACT_MIMES or lower.startswith(PREVIEWABLE_MIME_PREFIXES)


def build_content_disposition(filename: str, inline: bool = False) -> str:
    """Build RFC 5987 compatible Content-Disposition header preserving original filename."""
    disposition_type = "inline" if inline else "attachment"
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "_") or "download"
    utf8_encoded = quote(filename, safe="")
    return f'{disposition_type}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}'


def row_to_file_record(row, live_obj: Optional[dict] = None) -> FileRecord:
    """Convert a SQLite file row and optional live MinIO object info into a FileRecord."""
    mime_type = row["mime_type"]
    size_bytes = live_obj["size_bytes"] if live_obj else row["size_bytes"]
    etag = live_obj["etag"] if live_obj and live_obj.get("etag") else row["etag"]
    last_modified = live_obj["last_modified"] if live_obj and live_obj.get("last_modified") else row["last_modified"]
    return FileRecord(
        id=row["id"],
        file_name=row["original_filename"],
        mime_type=mime_type,
        category=categorize_file(mime_type, row["original_filename"]),
        size_bytes=size_bytes,
        upload_date=row["uploaded_at"],
        last_modified=last_modified,
        etag=etag,
        bucket=row["bucket"],
        object_key=row["object_key"],
        preview_supported=is_preview_supported(mime_type),
    )


def get_live_user_files(user_id: str) -> list[FileRecord]:
    """Fetch user files from SQLite reconciled against live objects in MinIO."""
    try:
        minio_objects = storage.list_objects(prefix=f"users/{user_id}/")
    except (BotoCoreError, ClientError) as exc:
        logger.error("Failed to list objects from MinIO: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Object storage service is currently unavailable.",
        ) from exc

    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM files WHERE user_id = ? ORDER BY uploaded_at DESC",
            (user_id,),
        ).fetchall()

        records: list[FileRecord] = []
        stale_ids: list[str] = []
        for row in rows:
            live_obj = minio_objects.get(row["object_key"])
            if live_obj is None:
                stale_ids.append(row["id"])
                continue
            records.append(row_to_file_record(row, live_obj))

        if stale_ids:
            placeholders = ",".join("?" for _ in stale_ids)
            conn.execute(f"DELETE FROM files WHERE id IN ({placeholders})", stale_ids)

    return records


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and ensure MinIO bucket exists on startup."""
    init_db()
    try:
        storage.ensure_bucket(retries=8, delay_seconds=1.5)
        logger.info("Connected to MinIO bucket '%s' at %s", storage.bucket, storage.endpoint)
    except Exception as exc:
        logger.warning("MinIO not immediately ready during startup: %s", exc)
    yield


app = FastAPI(
    title="BIGSKY AI DATA CONTAINER API",
    description="Cloud-native file storage, metadata management, and S3-compatible MinIO backend API.",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins_env = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000",
)
allowed_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.get("/health", tags=["System"])
def health_check():
    """Health check endpoint verifying database and MinIO readiness."""
    db_ok = False
    try:
        with get_db() as conn:
            conn.execute("SELECT 1").fetchone()
            db_ok = True
    except Exception:
        db_ok = False

    minio_ok = storage.is_healthy()
    status_text = "healthy" if (db_ok and minio_ok) else "degraded"
    return {
        "status": status_text,
        "database": "connected" if db_ok else "error",
        "minio": "connected" if minio_ok else "unavailable",
        "bucket": storage.bucket,
    }


@app.post("/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, tags=["Authentication"])
def signup(payload: SignupRequest):
    """Register a new user with Argon2 password hashing and return an access token."""
    username = payload.username.strip()
    email = payload.email.strip().lower()
    now = utc_now_iso()
    user_id = str(uuid.uuid4())
    password_hash = hash_password(payload.password)

    with get_db() as conn:
        existing_username = conn.execute(
            "SELECT 1 FROM users WHERE lower(username) = lower(?)",
            (username,),
        ).fetchone()
        if existing_username:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username is already taken. Please choose another.",
            )

        existing_email = conn.execute(
            "SELECT 1 FROM users WHERE lower(email) = lower(?)",
            (email,),
        ).fetchone()
        if existing_email:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        conn.execute(
            """
            INSERT INTO users (id, username, email, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, username, email, password_hash, now),
        )
        log_activity(
            conn=conn,
            activity_id=str(uuid.uuid4()),
            user_id=user_id,
            action="register",
            target_name=username,
            details="User account registered",
            created_at=now,
        )

    token, expires_in = create_access_token(user_id=user_id, username=username)
    return AuthResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserPublic(id=user_id, username=username, email=email, created_at=now),
        message="Account created successfully.",
    )


@app.post("/auth/login", response_model=AuthResponse, tags=["Authentication"])
def login(payload: LoginRequest):
    """Authenticate an existing user by email or username and return a JWT token."""
    identifier = payload.identifier.strip()
    now = utc_now_iso()

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT id, username, email, password_hash, created_at
            FROM users
            WHERE lower(email) = lower(?) OR lower(username) = lower(?)
            """,
            (identifier, identifier),
        ).fetchone()

        if row is None or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email/username or password.",
            )

        log_activity(
            conn=conn,
            activity_id=str(uuid.uuid4()),
            user_id=row["id"],
            action="login",
            target_name=row["username"],
            details="Signed in to workspace",
            created_at=now,
        )

    token, expires_in = create_access_token(user_id=row["id"], username=row["username"])
    return AuthResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserPublic(
            id=row["id"],
            username=row["username"],
            email=row["email"],
            created_at=row["created_at"],
        ),
        message="Login successful.",
    )


@app.post("/auth/logout", response_model=MessageResponse, tags=["Authentication"])
def logout(auth_data: tuple[UserPublic, dict] = Depends(get_current_auth)):
    """Revoke the active JWT token so it can no longer be used."""
    user, payload = auth_data
    jti = payload.get("jti")
    exp = int(payload.get("exp", 0))
    if jti:
        revoke_token(jti=jti, user_id=user.id, exp_timestamp=exp)
    return MessageResponse(message="Logged out successfully.")


@app.get("/auth/me", response_model=UserPublic, tags=["Authentication"])
def get_me(current_user: UserPublic = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return current_user


@app.put("/auth/password", response_model=MessageResponse, tags=["Authentication"])
def change_password(
    payload: PasswordChangeRequest,
    current_user: UserPublic = Depends(get_current_user),
):
    """Update the authenticated user's password after verifying the current password."""
    now = utc_now_iso()
    with get_db() as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?",
            (current_user.id,),
        ).fetchone()
        if row is None or not verify_password(payload.current_password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect.",
            )

        new_hash = hash_password(payload.new_password)
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (new_hash, current_user.id),
        )
        log_activity(
            conn=conn,
            activity_id=str(uuid.uuid4()),
            user_id=current_user.id,
            action="password_change",
            target_name=current_user.username,
            details="Updated account password",
            created_at=now,
        )
    return MessageResponse(message="Password updated successfully.")


@app.post("/files/upload", response_model=FileUploadResponse, status_code=status.HTTP_201_CREATED, tags=["Files"])
def upload_files(
    files: Optional[list[UploadFile]] = File(default=None),
    file: Optional[UploadFile] = File(default=None),
    current_user: UserPublic = Depends(get_current_user),
):
    """Upload one or more files to MinIO object storage and record metadata."""
    incoming: list[UploadFile] = []
    if files:
        incoming.extend(files)
    if file:
        incoming.append(file)

    if not incoming:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No files were provided for upload.",
        )

    existing_files = get_live_user_files(current_user.id)
    used_bytes = sum(item.size_bytes for item in existing_files)

    uploaded_records: list[FileRecord] = []

    for upload in incoming:
        original_name = os.path.basename(upload.filename or "unnamed_file").strip() or "unnamed_file"
        safe_name = sanitize_filename(original_name)
        mime_type = detect_mime_type(original_name, upload.content_type)

        upload.file.seek(0, os.SEEK_END)
        file_size = upload.file.tell()
        upload.file.seek(0)

        if file_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"'{original_name}' exceeds the maximum single-file size limit.",
            )
        if used_bytes + file_size > USER_STORAGE_QUOTA_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Uploading '{original_name}' exceeds your storage quota.",
            )

        file_id = str(uuid.uuid4())
        object_key = f"users/{current_user.id}/{file_id}/{safe_name}"
        now = utc_now_iso()

        try:
            head_meta = storage.upload_fileobj(
                file_obj=upload.file,
                object_key=object_key,
                content_type=mime_type,
                metadata={
                    "owner-id": current_user.id,
                    "file-id": file_id,
                    "original-filename": original_name.encode("ascii", "ignore").decode("ascii") or safe_name,
                },
            )
        except (BotoCoreError, ClientError) as exc:
            logger.error("MinIO upload failed for %s: %s", original_name, exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Failed to store '{original_name}' in MinIO object storage.",
            ) from exc
        finally:
            upload.file.close()

        stored_size = head_meta.get("content_length")
        actual_size = int(stored_size) if stored_size is not None else file_size
        etag = head_meta.get("etag")
        last_modified = head_meta.get("last_modified") or now

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO files (
                    id, user_id, original_filename, sanitized_filename,
                    object_key, bucket, mime_type, size_bytes, etag, uploaded_at, last_modified
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_id,
                    current_user.id,
                    original_name,
                    safe_name,
                    object_key,
                    storage.bucket,
                    mime_type,
                    actual_size,
                    etag,
                    now,
                    last_modified,
                ),
            )
            log_activity(
                conn=conn,
                activity_id=str(uuid.uuid4()),
                user_id=current_user.id,
                action="upload",
                target_name=original_name,
                details=f"Uploaded ({actual_size} bytes)",
                created_at=now,
            )

        used_bytes += actual_size
        uploaded_records.append(
            FileRecord(
                id=file_id,
                file_name=original_name,
                mime_type=mime_type,
                category=categorize_file(mime_type, original_name),
                size_bytes=actual_size,
                upload_date=now,
                last_modified=last_modified,
                etag=etag,
                bucket=storage.bucket,
                object_key=object_key,
                preview_supported=is_preview_supported(mime_type),
            )
        )

    return FileUploadResponse(
        message=f"Uploaded {len(uploaded_records)} file(s) successfully.",
        uploaded_count=len(uploaded_records),
        files=uploaded_records,
    )


@app.get("/files", response_model=FileListResponse, tags=["Files"])
def list_files(
    search: Optional[str] = Query(default=None, description="Search by filename"),
    file_type: Optional[str] = Query(default=None, description="Filter by category"),
    sort_by: str = Query(default="date", pattern="^(name|date|size)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    current_user: UserPublic = Depends(get_current_user),
):
    """Retrieve authenticated user's files from MinIO with search, filter, and sorting."""
    records = get_live_user_files(current_user.id)

    if search:
        q = search.strip().lower()
        records = [item for item in records if q in item.file_name.lower() or q in item.mime_type.lower()]

    if file_type and file_type.lower() != "all":
        ft = file_type.strip().lower()
        records = [
            item
            for item in records
            if item.category.lower() == ft or ft in item.mime_type.lower()
        ]

    reverse = sort_order == "desc"
    if sort_by == "name":
        records.sort(key=lambda item: item.file_name.lower(), reverse=reverse)
    elif sort_by == "size":
        records.sort(key=lambda item: item.size_bytes, reverse=reverse)
    else:
        records.sort(key=lambda item: item.upload_date, reverse=reverse)

    return FileListResponse(total=len(records), files=records)


@app.get("/files/{file_id}", response_model=FileMetadataResponse, tags=["Files"])
def get_file_metadata(file_id: str, current_user: UserPublic = Depends(get_current_user)):
    """Retrieve complete file metadata from database and live MinIO object headers."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM files WHERE id = ? AND user_id = ?",
            (file_id, current_user.id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found or access denied.",
        )

    object_exists = True
    live_meta: dict = {}
    try:
        live_meta = storage.head_object(row["object_key"])
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in {"404", "NoSuchKey", "NotFound"}:
            object_exists = False
        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Failed to retrieve object metadata from MinIO.",
            ) from exc
    except BotoCoreError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Object storage service is currently unavailable.",
        ) from exc

    mime_type = live_meta.get("content_type") or row["mime_type"]
    size_bytes = live_meta.get("content_length") if live_meta.get("content_length") is not None else row["size_bytes"]
    return FileMetadataResponse(
        id=row["id"],
        file_name=row["original_filename"],
        file_size=int(size_bytes),
        mime_type=mime_type,
        category=categorize_file(mime_type, row["original_filename"]),
        upload_date=row["uploaded_at"],
        last_modified_date=live_meta.get("last_modified") or row["last_modified"],
        etag=live_meta.get("etag") or row["etag"],
        storage_bucket=live_meta.get("bucket") or row["bucket"],
        object_key=row["object_key"],
        preview_supported=is_preview_supported(mime_type),
        object_exists_in_storage=object_exists,
    )


@app.get("/files/{file_id}/download", tags=["Files"])
def download_file(
    file_id: str,
    inline: bool = Query(default=False, description="Render inline for browser preview instead of download"),
    current_user: UserPublic = Depends(get_current_user),
):
    """Stream the original file from MinIO to the authenticated owner."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM files WHERE id = ? AND user_id = ?",
            (file_id, current_user.id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found or access denied.",
        )

    try:
        stream, meta = storage.stream_object(row["object_key"])
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in {"404", "NoSuchKey", "NotFound"}:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Object no longer exists in MinIO storage.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to download object from MinIO.",
        ) from exc
    except BotoCoreError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Object storage service is currently unavailable.",
        ) from exc

    if not inline:
        with get_db() as conn:
            log_activity(
                conn=conn,
                activity_id=str(uuid.uuid4()),
                user_id=current_user.id,
                action="download",
                target_name=row["original_filename"],
                details="Downloaded file",
                created_at=utc_now_iso(),
            )

    headers = {
        "Content-Disposition": build_content_disposition(row["original_filename"], inline=inline),
    }
    if meta.get("content_length") is not None:
        headers["Content-Length"] = str(meta["content_length"])

    media_type = row["mime_type"] or meta.get("content_type") or "application/octet-stream"
    return StreamingResponse(stream, media_type=media_type, headers=headers)


@app.delete("/files/{file_id}", response_model=MessageResponse, tags=["Files"])
def delete_file(file_id: str, current_user: UserPublic = Depends(get_current_user)):
    """Delete an object from MinIO and remove its metadata record from SQLite."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM files WHERE id = ? AND user_id = ?",
            (file_id, current_user.id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found or access denied.",
        )

    try:
        storage.delete_object(row["object_key"])
    except (BotoCoreError, ClientError) as exc:
        logger.error("Failed to delete MinIO object %s: %s", row["object_key"], exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to delete file from MinIO object storage.",
        ) from exc

    now = utc_now_iso()
    with get_db() as conn:
        conn.execute("DELETE FROM files WHERE id = ? AND user_id = ?", (file_id, current_user.id))
        log_activity(
            conn=conn,
            activity_id=str(uuid.uuid4()),
            user_id=current_user.id,
            action="delete",
            target_name=row["original_filename"],
            details="Permanently deleted file",
            created_at=now,
        )

    return MessageResponse(message=f"'{row['original_filename']}' deleted successfully.")


@app.get("/dashboard/stats", response_model=DashboardStatsResponse, tags=["Dashboard"])
def get_dashboard_stats(current_user: UserPublic = Depends(get_current_user)):
    """Calculate dynamic storage statistics, type distribution, recent files, and activity."""
    records = get_live_user_files(current_user.id)

    total_files = len(records)
    total_storage_used = sum(item.size_bytes for item in records)
    storage_available = max(0, USER_STORAGE_QUOTA_BYTES - total_storage_used)
    storage_usage_percent = (
        round((total_storage_used / USER_STORAGE_QUOTA_BYTES) * 100, 2)
        if USER_STORAGE_QUOTA_BYTES > 0
        else 0.0
    )

    seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
    recent_uploads_count = 0
    category_buckets: dict[str, dict[str, int]] = {}

    for item in records:
        try:
            uploaded_dt = datetime.fromisoformat(item.upload_date)
            if uploaded_dt.tzinfo is None:
                uploaded_dt = uploaded_dt.replace(tzinfo=timezone.utc)
            if uploaded_dt >= seven_days_ago:
                recent_uploads_count += 1
        except ValueError:
            pass

        bucket = category_buckets.setdefault(item.category, {"count": 0, "size_bytes": 0})
        bucket["count"] += 1
        bucket["size_bytes"] += item.size_bytes

    distribution: list[FileTypeDistributionItem] = []
    for category, values in sorted(category_buckets.items(), key=lambda pair: pair[1]["size_bytes"], reverse=True):
        pct = round((values["count"] / total_files) * 100, 1) if total_files > 0 else 0.0
        distribution.append(
            FileTypeDistributionItem(
                category=category,
                count=values["count"],
                size_bytes=values["size_bytes"],
                percentage=pct,
            )
        )

    with get_db() as conn:
        activity_rows = conn.execute(
            """
            SELECT id, action, target_name, details, created_at
            FROM activity_logs
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT 15
            """,
            (current_user.id,),
        ).fetchall()

    recent_activity = [
        ActivityItem(
            id=row["id"],
            action=row["action"],
            target_name=row["target_name"],
            details=row["details"],
            created_at=row["created_at"],
        )
        for row in activity_rows
    ]

    return DashboardStatsResponse(
        total_files=total_files,
        total_storage_used=total_storage_used,
        storage_quota_bytes=USER_STORAGE_QUOTA_BYTES,
        storage_available=storage_available,
        storage_usage_percent=min(100.0, storage_usage_percent),
        recent_uploads_count=recent_uploads_count,
        file_type_distribution=distribution,
        recent_files=records[:6],
        recent_activity=recent_activity,
    )
