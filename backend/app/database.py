import sqlite3

from sqlmodel import SQLModel, Session, create_engine

from .config import settings

connect_args = {"check_same_thread": False}
engine = create_engine(settings.database_url, echo=False, connect_args=connect_args)

# Columns added after a table first shipped. There's no Alembic in this
# project (single-user local SQLite file), so this is the lightweight
# idiomatic fix: create_all() only creates missing *tables*, it never
# alters existing ones, so a pre-existing local app.db needs these added
# by hand, once, harmlessly, on every startup.
_NEW_COLUMNS = [
    ("application", "research_notes", "TEXT NOT NULL DEFAULT ''"),
    ("application", "error_message", "TEXT NOT NULL DEFAULT ''"),
    ("application", "unanswered_required_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("profile", "preferred_countries", "TEXT NOT NULL DEFAULT '[]'"),
    ("profile", "remote_ok", "INTEGER NOT NULL DEFAULT 1"),
    ("profile", "target_titles", "TEXT NOT NULL DEFAULT ''"),
]


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    with engine.connect() as conn:
        raw = conn.connection  # sqlite3.Connection
        for table, column, ddl_type in _NEW_COLUMNS:
            try:
                raw.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}")
            except sqlite3.OperationalError:
                pass  # column already exists
        raw.commit()


def get_session():
    # expire_on_commit=False: several routes commit more than once (e.g.
    # add_job commits the Job, then commits a related Application) and
    # then return the first object. With the default expire-on-commit
    # behavior, that second commit silently expires the first object's
    # loaded attributes, and FastAPI's response serialization ends up
    # returning `{}` instead of erroring -- a genuinely confusing bug to
    # chase. Disabling it trades a little staleness risk (irrelevant here,
    # single-user local app) for correctness that's obvious when it breaks.
    with Session(engine, expire_on_commit=False) as session:
        yield session
