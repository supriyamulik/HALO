#!/usr/bin/env python3
"""
Backfill Script: Index Existing Documents
==========================================
Idempotent script to chunk and index documents uploaded before Phase 3.
Safe to run multiple times - skips already-indexed documents.
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlmodel import Session, create_engine, select
from app.workspace.model import MatterDocument, DocumentChunk
from app.documents.chunker import prepare_chunks_for_indexing
from app.documents.indexer import index_document_chunks
from app.retrieval.service import HybridRetrievalService


def backfill_document_chunks(dry_run: bool = False):
    """
    Index all documents that have extracted_text but no chunks.
    
    Args:
        dry_run: If True, only report what would be done without making changes
    """
    db_path = Path(__file__).resolve().parent.parent / "halo.db"
    engine = create_engine(f"sqlite:///{db_path}")
    
    with Session(engine) as session:
        # Find documents with text but no chunks
        docs_with_text = session.exec(
            select(MatterDocument)
            .where(MatterDocument.extracted_text.isnot(None))
            .where(MatterDocument.upload_status == "READY")
        ).all()
        
        print(f"Found {len(docs_with_text)} documents with extracted text")
        
        # Check which already have chunks
        indexed_count = 0
        skipped_count = 0
        error_count = 0
        
        for doc in docs_with_text:
            # Check if already indexed
            existing_chunks = session.exec(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == doc.id)
            ).first()
            
            if existing_chunks:
                skipped_count += 1
                continue
            
            # Skip if text too short
            if not doc.extracted_text or len(doc.extracted_text.strip()) < 100:
                print(f"  Skipping {doc.title} (text too short: {len(doc.extracted_text or '')} chars)")
                skipped_count += 1
                continue
            
            if dry_run:
                print(f"  [DRY RUN] Would index: {doc.title} ({len(doc.extracted_text)} chars)")
                indexed_count += 1
                continue
            
            # Index the document
            try:
                print(f"  Indexing: {doc.title} ({len(doc.extracted_text)} chars)")
                
                chunk_records = prepare_chunks_for_indexing(
                    document_id=doc.id,
                    matter_id=doc.matter_id,
                    firm_id=doc.firm_id,
                    extracted_text=doc.extracted_text
                )
                
                # Get embedding model (may be None)
                retrieval_service = HybridRetrievalService.get_instance()
                retrieval_service._ensure_dense_encoder()
                
                chunk_count = index_document_chunks(
                    db_session=session,
                    document_id=doc.id,
                    chunk_records=chunk_records,
                    embedding_model=retrieval_service.embedding_model,
                    embedding_tokenizer=retrieval_service.embedding_tokenizer
                )
                
                print(f"    ✓ Indexed {chunk_count} chunks")
                indexed_count += 1
                
            except Exception as e:
                print(f"    ✗ Error indexing {doc.title}: {e}")
                error_count += 1
        
        print(f"\nSummary:")
        print(f"  Indexed: {indexed_count}")
        print(f"  Skipped (already indexed or too short): {skipped_count}")
        print(f"  Errors: {error_count}")
        
        if dry_run:
            print(f"\n[DRY RUN] No changes made. Run without --dry-run to execute.")
        
        return indexed_count, skipped_count, error_count


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Backfill document chunks for existing documents")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without making changes")
    args = parser.parse_args()
    
    indexed, skipped, errors = backfill_document_chunks(dry_run=args.dry_run)
    sys.exit(0 if errors == 0 else 1)
