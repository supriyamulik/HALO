"""
Migration: Add Document Intelligence columns to MatterDocument table
=====================================================================
Adds:
  - extracted_text TEXT
  - ocr_applied BOOLEAN DEFAULT 0
  - summary TEXT
  - upload_status VARCHAR DEFAULT 'PENDING'

Safe for existing data: all columns are nullable or have defaults.
"""

import sqlite3
import sys
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "halo.db"


def migrate():
    if not DB_PATH.exists():
        print(f"✓ Database {DB_PATH} does not exist — no migration needed.")
        return

    conn = sqlite3.connect(str(DB_PATH))
    cursor = conn.cursor()

    # Check if columns already exist
    cursor.execute("PRAGMA table_info(matter_documents);")
    existing_cols = {row[1] for row in cursor.fetchall()}

    migrations_needed = []
    if "extracted_text" not in existing_cols:
        migrations_needed.append("ALTER TABLE matter_documents ADD COLUMN extracted_text TEXT;")
    if "ocr_applied" not in existing_cols:
        migrations_needed.append("ALTER TABLE matter_documents ADD COLUMN ocr_applied INTEGER DEFAULT 0;")
    if "summary" not in existing_cols:
        migrations_needed.append("ALTER TABLE matter_documents ADD COLUMN summary TEXT;")
    if "upload_status" not in existing_cols:
        migrations_needed.append("ALTER TABLE matter_documents ADD COLUMN upload_status VARCHAR DEFAULT 'PENDING';")

    if not migrations_needed:
        print("✓ All Document Intelligence columns already exist. No migration needed.")
        conn.close()
        return

    print(f"⚙ Applying {len(migrations_needed)} schema changes to {DB_PATH}...")
    for sql in migrations_needed:
        print(f"  → {sql}")
        cursor.execute(sql)

    conn.commit()
    conn.close()
    print("✓ Migration complete. All Document Intelligence columns added.")


if __name__ == "__main__":
    try:
        migrate()
    except Exception as e:
        print(f"✗ Migration failed: {e}", file=sys.stderr)
        sys.exit(1)
