import json
import logging
import os
from datetime import datetime
from io import BytesIO
from uuid import uuid4

from minio import Minio
from prometheus_client import Counter

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
audit_errors = Counter("audit_errors_total", "Failed writes to MinIO")
storage = Minio(
    os.getenv("MINIO_ENDPOINT", "127.0.0.1:9000"),
    access_key=os.environ["MINIO_ROOT_USER"],
    secret_key=os.environ["MINIO_ROOT_PASSWORD"],
    secure=False,
)


def record_action(action: str, user_id: int, timestamp: datetime) -> None:
    """FastAPI runs this synchronous background task in a thread pool."""
    logger.info("Notification: %s user %d", action, user_id)
    body = json.dumps({
        "action": action,
        "user_id": user_id,
        "timestamp": timestamp.isoformat(),
    }).encode()
    try:
        storage.put_object(
            "audit", f"{uuid4()}.json", BytesIO(body), len(body),
            content_type="application/json",
        )
    except Exception:
        audit_errors.inc()
        logger.exception("Could not audit %s for user %d", action, user_id)
