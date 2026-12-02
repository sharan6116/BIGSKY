"""MinIO S3-compatible object storage integration using Boto3."""

import logging
import os
import time
from typing import BinaryIO, Iterator

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger("bigsky.storage")


class MinIOStorage:
    """Wrapper around Boto3 S3 client tailored for MinIO object storage."""

    def __init__(self) -> None:
        self.endpoint = os.getenv("MINIO_ENDPOINT", "http://minio:9000")
        self.access_key = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
        self.secret_key = os.getenv("MINIO_SECRET_KEY", "minioadmin123")
        self.bucket = os.getenv("MINIO_BUCKET", "bigsky-files")
        self.region = os.getenv("MINIO_REGION", "us-east-1")
        self._client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name=self.region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def ensure_bucket(self, retries: int = 5, delay_seconds: float = 1.5) -> None:
        """Ensure the target MinIO bucket exists, retrying briefly during startup."""
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                self._client.head_bucket(Bucket=self.bucket)
                return
            except ClientError as exc:
                error_code = str(exc.response.get("Error", {}).get("Code", ""))
                if error_code in {"404", "NoSuchBucket", "NotFound"}:
                    try:
                        self._client.create_bucket(Bucket=self.bucket)
                        logger.info("Created MinIO bucket '%s'", self.bucket)
                        return
                    except ClientError as create_exc:
                        create_code = str(create_exc.response.get("Error", {}).get("Code", ""))
                        if create_code in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                            return
                        last_error = create_exc
                else:
                    last_error = exc
            except BotoCoreError as exc:
                last_error = exc

            if attempt < retries:
                time.sleep(delay_seconds)

        if last_error is not None:
            raise last_error

    def is_healthy(self) -> bool:
        """Verify MinIO connectivity and bucket availability."""
        try:
            self._client.head_bucket(Bucket=self.bucket)
            return True
        except Exception:
            return False

    def upload_fileobj(
        self,
        file_obj: BinaryIO,
        object_key: str,
        content_type: str,
        metadata: dict[str, str] | None = None,
    ) -> dict:
        """Upload a file stream to MinIO and return its live object metadata."""
        self.ensure_bucket(retries=2, delay_seconds=0.5)
        file_obj.seek(0)
        extra_args: dict = {"ContentType": content_type}
        if metadata:
            extra_args["Metadata"] = metadata

        self._client.upload_fileobj(
            Fileobj=file_obj,
            Bucket=self.bucket,
            Key=object_key,
            ExtraArgs=extra_args,
        )
        return self.head_object(object_key)

    def head_object(self, object_key: str) -> dict:
        """Retrieve object metadata (ETag, ContentLength, LastModified, ContentType)."""
        response = self._client.head_object(Bucket=self.bucket, Key=object_key)
        last_modified = response.get("LastModified")
        etag = response.get("ETag", "")
        return {
            "etag": etag.strip('"') if isinstance(etag, str) else None,
            "content_length": response.get("ContentLength"),
            "content_type": response.get("ContentType"),
            "last_modified": last_modified.isoformat() if last_modified else None,
            "bucket": self.bucket,
            "object_key": object_key,
        }

    def list_objects(self, prefix: str) -> dict[str, dict]:
        """List all objects under a user prefix and return a dict keyed by object key."""
        self.ensure_bucket(retries=1, delay_seconds=0.2)
        paginator = self._client.get_paginator("list_objects_v2")
        objects: dict[str, dict] = {}
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                key = item["Key"]
                etag = item.get("ETag", "")
                last_modified = item.get("LastModified")
                objects[key] = {
                    "etag": etag.strip('"') if isinstance(etag, str) else None,
                    "size_bytes": item.get("Size", 0),
                    "last_modified": last_modified.isoformat() if last_modified else None,
                }
        return objects

    def stream_object(self, object_key: str, chunk_size: int = 1024 * 256) -> tuple[Iterator[bytes], dict]:
        """Fetch an object from MinIO and return a streaming byte iterator and headers."""
        response = self._client.get_object(Bucket=self.bucket, Key=object_key)
        body = response["Body"]

        def iter_chunks() -> Iterator[bytes]:
            try:
                while True:
                    chunk = body.read(chunk_size)
                    if not chunk:
                        break
                    yield chunk
            finally:
                body.close()

        meta = {
            "content_type": response.get("ContentType", "application/octet-stream"),
            "content_length": response.get("ContentLength"),
            "etag": str(response.get("ETag", "")).strip('"'),
        }
        return iter_chunks(), meta

    def delete_object(self, object_key: str) -> None:
        """Delete an object from MinIO."""
        self._client.delete_object(Bucket=self.bucket, Key=object_key)


storage = MinIOStorage()
