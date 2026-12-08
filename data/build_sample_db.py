"""
Builds a realistic sample SQLite database at data/wdw_sample.db using the
relational schema from the Walt Disney World wait-time pipeline:
  - parks
  - attractions
  - wait_snapshots

Run once locally (or as part of setup) to create or refresh data/wdw_sample.db.
Uses only the Python 3 standard library.
"""

import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DB_PATH = PROJECT_ROOT / "data" / "wdw_sample.db"


def create_sample_database(db_path: Path = SAMPLE_DB_PATH) -> None:
    """Creates and populates data/wdw_sample.db with sample WDW telemetry."""
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Remove old file if rebuilding cleanly
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("PRAGMA foreign_keys = ON;")

    cursor.execute("""
        CREATE TABLE parks (
            park_id TEXT PRIMARY KEY,
            park_name TEXT NOT NULL,
            short_name TEXT NOT NULL
        );
    """)

    cursor.execute("""
        CREATE TABLE attractions (
            attraction_id TEXT PRIMARY KEY,
            park_id TEXT NOT NULL,
            name TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            first_seen_utc TEXT NOT NULL,
            last_seen_utc TEXT NOT NULL,
            FOREIGN KEY (park_id) REFERENCES parks (park_id)
        );
    """)

    cursor.execute("""
        CREATE TABLE wait_snapshots (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            attraction_id TEXT NOT NULL,
            recorded_at_utc TEXT NOT NULL,
            status TEXT NOT NULL,
            wait_minutes INTEGER,
            FOREIGN KEY (attraction_id) REFERENCES attractions (attraction_id)
        );
    """)

    parks = [
        ("75ea578a-adc8-4116-a54d-dccb60765ef9", "Magic Kingdom", "MK"),
        ("47f90d2c-e191-4239-a466-5892ef59a88b", "EPCOT", "EP"),
        ("288747d1-8b4f-4a64-867e-ea7c9b27bad8", "Hollywood Studios", "HS"),
        ("1c84a229-8862-4648-9c71-378ddd2c7693", "Animal Kingdom", "AK"),
    ]
    cursor.executemany(
        "INSERT INTO parks (park_id, park_name, short_name) VALUES (?, ?, ?);",
        parks,
    )

    attractions = [
        # Magic Kingdom
        ("mk-space-mtn", "75ea578a-adc8-4116-a54d-dccb60765ef9", "Space Mountain", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("mk-haunted-mansion", "75ea578a-adc8-4116-a54d-dccb60765ef9", "Haunted Mansion", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("mk-pirates", "75ea578a-adc8-4116-a54d-dccb60765ef9", "Pirates of the Caribbean", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("mk-peter-pan", "75ea578a-adc8-4116-a54d-dccb60765ef9", "Peter Pan's Flight", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        # EPCOT
        ("ep-guardians", "47f90d2c-e191-4239-a466-5892ef59a88b", "Guardians of the Galaxy: Cosmic Rewind", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("ep-remy", "47f90d2c-e191-4239-a466-5892ef59a88b", "Remy's Ratatouille Adventure", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("ep-spaceship-earth", "47f90d2c-e191-4239-a466-5892ef59a88b", "Spaceship Earth", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        # Hollywood Studios
        ("hs-rise", "288747d1-8b4f-4a64-867e-ea7c9b27bad8", "Star Wars: Rise of the Resistance", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("hs-tower", "288747d1-8b4f-4a64-867e-ea7c9b27bad8", "The Twilight Zone Tower of Terror", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("hs-slinky", "288747d1-8b4f-4a64-867e-ea7c9b27bad8", "Slinky Dog Dash", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        # Animal Kingdom
        ("ak-avatar", "1c84a229-8862-4648-9c71-378ddd2c7693", "Avatar Flight of Passage", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("ak-kilimanjaro", "1c84a229-8862-4648-9c71-378ddd2c7693", "Kilimanjaro Safaris", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
        ("ak-everest", "1c84a229-8862-4648-9c71-378ddd2c7693", "Expedition Everest - Legend of the Forbidden Mountain", "ATTRACTION", "2026-11-01T12:00:00Z", "2026-11-02T18:00:00Z"),
    ]
    cursor.executemany(
        """
        INSERT INTO attractions (attraction_id, park_id, name, entity_type, first_seen_utc, last_seen_utc)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        attractions,
    )

    # Historical + latest snapshots across 3 timestamps so averages and spikes are meaningful
    snapshots = [
        # Snapshot 1: 2026-11-02T06:00:00Z
        ("mk-space-mtn", "2026-11-02T06:00:00Z", "OPERATING", 35),
        ("mk-haunted-mansion", "2026-11-02T06:00:00Z", "OPERATING", 25),
        ("mk-pirates", "2026-11-02T06:00:00Z", "OPERATING", 20),
        ("mk-peter-pan", "2026-11-02T06:00:00Z", "OPERATING", 55),
        ("ep-guardians", "2026-11-02T06:00:00Z", "OPERATING", 70),
        ("ep-remy", "2026-11-02T06:00:00Z", "OPERATING", 50),
        ("ep-spaceship-earth", "2026-11-02T06:00:00Z", "OPERATING", 15),
        ("hs-rise", "2026-11-02T06:00:00Z", "OPERATING", 85),
        ("hs-tower", "2026-11-02T06:00:00Z", "OPERATING", 45),
        ("hs-slinky", "2026-11-02T06:00:00Z", "OPERATING", 65),
        ("ak-avatar", "2026-11-02T06:00:00Z", "OPERATING", 75),
        ("ak-kilimanjaro", "2026-11-02T06:00:00Z", "OPERATING", 30),
        ("ak-everest", "2026-11-02T06:00:00Z", "OPERATING", 25),

        # Snapshot 2: 2026-11-02T12:00:00Z
        ("mk-space-mtn", "2026-11-02T12:00:00Z", "OPERATING", 50),
        ("mk-haunted-mansion", "2026-11-02T12:00:00Z", "OPERATING", 40),
        ("mk-pirates", "2026-11-02T12:00:00Z", "OPERATING", 30),
        ("mk-peter-pan", "2026-11-02T12:00:00Z", "OPERATING", 70),
        ("ep-guardians", "2026-11-02T12:00:00Z", "OPERATING", 95),
        ("ep-remy", "2026-11-02T12:00:00Z", "OPERATING", 65),
        ("ep-spaceship-earth", "2026-11-02T12:00:00Z", "CLOSED", None),
        ("hs-rise", "2026-11-02T12:00:00Z", "DOWN", None),
        ("hs-tower", "2026-11-02T12:00:00Z", "OPERATING", 60),
        ("hs-slinky", "2026-11-02T12:00:00Z", "OPERATING", 80),
        ("ak-avatar", "2026-11-02T12:00:00Z", "OPERATING", 95),
        ("ak-kilimanjaro", "2026-11-02T12:00:00Z", "OPERATING", 45),
        ("ak-everest", "2026-11-02T12:00:00Z", "OPERATING", 35),

        # Snapshot 3 (Latest): 2026-11-02T18:00:00Z
        ("mk-space-mtn", "2026-11-02T18:00:00Z", "OPERATING", 85),   # Spike vs earlier 35m and 50m
        ("mk-haunted-mansion", "2026-11-02T18:00:00Z", "OPERATING", 35),
        ("mk-pirates", "2026-11-02T18:00:00Z", "DOWN", None),
        ("mk-peter-pan", "2026-11-02T18:00:00Z", "OPERATING", 75),
        ("ep-guardians", "2026-11-02T18:00:00Z", "OPERATING", 110),
        ("ep-remy", "2026-11-02T18:00:00Z", "OPERATING", 60),
        ("ep-spaceship-earth", "2026-11-02T18:00:00Z", "OPERATING", 20),
        ("hs-rise", "2026-11-02T18:00:00Z", "OPERATING", 95),
        ("hs-tower", "2026-11-02T18:00:00Z", "DOWN", None),
        ("hs-slinky", "2026-11-02T18:00:00Z", "OPERATING", 85),
        ("ak-avatar", "2026-11-02T18:00:00Z", "OPERATING", 105),
        ("ak-kilimanjaro", "2026-11-02T18:00:00Z", "CLOSED", None),
        ("ak-everest", "2026-11-02T18:00:00Z", "OPERATING", 40),
    ]
    cursor.executemany(
        """
        INSERT INTO wait_snapshots (attraction_id, recorded_at_utc, status, wait_minutes)
        VALUES (?, ?, ?, ?);
        """,
        snapshots,
    )

    conn.commit()
    conn.close()
    print(f"Sample database created successfully at: {db_path}")


if __name__ == "__main__":
    create_sample_database()
