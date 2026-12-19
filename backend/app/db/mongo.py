"""MongoDB connection setup and index definitions."""

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.schemas.incidents import ACTIVE_INCIDENT_STATUSES

logger = get_logger(__name__)

# Collection names kept in one place so repositories stay consistent.
READINGS_COLLECTION = "readings"
INCIDENTS_COLLECTION = "incidents"
EVENTS_COLLECTION = "workflow_events"


def create_mongo_client(settings: Settings | None = None) -> MongoClient:
    """Create a timezone-aware synchronous PyMongo client."""
    cfg = settings or get_settings()
    return MongoClient(
        cfg.mongo_uri,
        serverSelectionTimeoutMS=5000,
        tz_aware=True,
    )


def get_database(
    client: MongoClient,
    settings: Settings | None = None,
) -> Database:
    """Return the configured SmartFactory AI MongoDB database."""
    cfg = settings or get_settings()
    return client[cfg.mongo_db_name]


def ensure_indexes(db: Database) -> None:
    """Create indexes for fast queries and active-incident deduplication."""
    # Readings: fetch latest telemetry per machine quickly.
    db[READINGS_COLLECTION].create_index(
        [("machine_id", ASCENDING), ("timestamp", DESCENDING)],
        name="idx_readings_machine_time",
    )

    # Incidents: unique ID, dashboard filter, and active-only dedup constraint.
    incidents = db[INCIDENTS_COLLECTION]
    incidents.create_index(
        [("incident_id", ASCENDING)],
        unique=True,
        name="idx_incidents_incident_id",
    )
    active_values = [status.value for status in ACTIVE_INCIDENT_STATUSES]
    incidents.create_index(
        [("machine_id", ASCENDING), ("anomaly_type", ASCENDING)],
        unique=True,
        partialFilterExpression={"status": {"$in": active_values}},
        name="idx_incidents_active_dedup",
    )
    incidents.create_index(
        [("status", ASCENDING), ("last_seen_at", DESCENDING)],
        name="idx_incidents_status_last_seen",
    )

    # Workflow events: unique ID plus fast machine and incident timelines.
    events = db[EVENTS_COLLECTION]
    events.create_index(
        [("event_id", ASCENDING)],
        unique=True,
        name="idx_events_event_id",
    )
    events.create_index(
        [("machine_id", ASCENDING), ("timestamp", DESCENDING)],
        name="idx_events_machine_time",
    )
    events.create_index(
        [("incident_id", ASCENDING), ("timestamp", ASCENDING)],
        name="idx_events_incident_time",
    )

    logger.info("MongoDB indexes ensured for database '%s'", db.name)


def ping_database(client: MongoClient) -> bool:
    """Return True if MongoDB responds to a ping, False otherwise."""
    try:
        client.admin.command("ping")
        return True
    except PyMongoError as exc:
        logger.warning("MongoDB ping failed: %s", exc)
        return False
