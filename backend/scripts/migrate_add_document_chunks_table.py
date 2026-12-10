#!/usr/bin/env python3
"""
Migration: Add document_chunks table for Phase 3 RAG
====================================================
Creates the document_chunks table with proper indexes for matter/firm scoped retrieval.
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "halo.db"

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS document_chunks (
    id TEXT PRIMARY KEY NOT NULL,
    document_id TEXT NOT NULL,
    matter_id TEXT NOT NULL,
    firm_id TEXT NOT NULL DEFAULT 'firm_default',
    chunk_index INTEGER NOT NULL,
    chunk_text TEXT NOT NULL,
    embedding_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES matter_documents(id)
);
"""

CREATE_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id ON document_chunks(document_id);",
    "CREATE INDEX IF NOT EXISTS idx_document_chunks_matter_id ON document_chunks(matter_id);",
    "CREATE INDEX IF NOT EXISTS idx_document_chunks_firm_id ON document_chunks(firm_id);",
]


def run_migration():
    if not DB_PATH.exists():
        print(f"❌ Database not found at {DB_PATH}")
        return False

    conn = sqlite3.connect(str(DB_PATH))
    cursor = conn.cursor()

    try:
        # Create table
        cursor.execute(CREATE_TABLE_SQL)
        print("✅ Created document_chunks table")

        # Create indexes
        for idx_sql in CREATE_INDEXES_SQL:
            cursor.execute(idx_sql)
        print("✅ Created indexes for document_chunks")

        conn.commit()
        print("✅ Migration completed successfully")
        return True

    except sqlite3.Error as e:
        print(f"❌ Migration failed: {e}")
        conn.rollback()
        return False

    finally:
        conn.close()


if __name__ == "__main__":
    success = run_migration()
    exit(0 if success else 1)
