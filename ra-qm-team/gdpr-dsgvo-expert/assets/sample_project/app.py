"""Sound sample: no personal data in source, secrets from the environment."""
import logging
import os

logger = logging.getLogger(__name__)
DB_PASSWORD = os.environ["DB_PASSWORD"]
SESSION_TTL_DAYS = 30


def create_user(user_id, email_hash):
    logger.info("user created id=%s", user_id)
    return {"id": user_id, "email_hash": email_hash}


def contact_page():
    return "Write to support@example.com"
