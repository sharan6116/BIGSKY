"""Pydantic request and response schemas for BigSky AI Data Container."""

import re
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,32}$")


class SignupRequest(BaseModel):
    """Payload for registering a new user account."""

    username: str = Field(..., min_length=3, max_length=32)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not USERNAME_PATTERN.match(cleaned):
            raise ValueError(
                "Username must be 3-32 characters and contain only letters, numbers, underscores, or hyphens."
            )
        return cleaned

    @model_validator(mode="after")
    def validate_passwords_match(self) -> "SignupRequest":
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        return self


class LoginRequest(BaseModel):
    """Payload for authenticating via email or username."""

    identifier: str = Field(..., min_length=1, max_length=254, description="Email address or username")
    password: str = Field(..., min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    """Payload for updating the authenticated user's password."""

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_new_password: str = Field(..., min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_new_passwords(self) -> "PasswordChangeRequest":
        if self.new_password != self.confirm_new_password:
            raise ValueError("New password and confirmation do not match.")
        if self.current_password == self.new_password:
            raise ValueError("New password must be different from your current password.")
        return self


class UserPublic(BaseModel):
    """Public user profile returned to authenticated clients."""

    id: str
    username: str
    email: str
    created_at: str


class AuthResponse(BaseModel):
    """Authentication response carrying JWT access token and user profile."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic
    message: str


class MessageResponse(BaseModel):
    """Standard status message response."""

    message: str


class FileRecord(BaseModel):
    """Summary representation of an uploaded file."""

    id: str
    file_name: str
    mime_type: str
    category: str
    size_bytes: int
    upload_date: str
    last_modified: Optional[str] = None
    etag: Optional[str] = None
    bucket: str
    object_key: str
    preview_supported: bool


class FileUploadResponse(BaseModel):
    """Response returned after uploading one or more files."""

    message: str
    uploaded_count: int
    files: list[FileRecord]


class FileListResponse(BaseModel):
    """List of files belonging to the authenticated user."""

    total: int
    files: list[FileRecord]


class FileMetadataResponse(BaseModel):
    """Detailed file metadata combining database and live MinIO object attributes."""

    id: str
    file_name: str
    file_size: int
    mime_type: str
    category: str
    upload_date: str
    last_modified_date: Optional[str] = None
    etag: Optional[str] = None
    storage_bucket: str
    object_key: str
    preview_supported: bool
    object_exists_in_storage: bool


class ActivityItem(BaseModel):
    """Single user activity log entry."""

    id: str
    action: str
    target_name: Optional[str] = None
    details: Optional[str] = None
    created_at: str


class FileTypeDistributionItem(BaseModel):
    """Count and total size for a file category."""

    category: str
    count: int
    size_bytes: int
    percentage: float


class DashboardStatsResponse(BaseModel):
    """Dynamic dashboard metrics computed from backend database and MinIO."""

    total_files: int
    total_storage_used: int
    storage_quota_bytes: int
    storage_available: int
    storage_usage_percent: float
    recent_uploads_count: int
    file_type_distribution: list[FileTypeDistributionItem]
    recent_files: list[FileRecord]
    recent_activity: list[ActivityItem]
