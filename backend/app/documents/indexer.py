"""
Document Indexing Service
==========================
Indexes document chunks into the database with embeddings,
integrating with HALO's existing BGE-large-en-v1.5 embedding model.
"""

import json
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from sqlmodel import Session, select
from app.workspace.model import DocumentChunk, MatterDocument, generate_uuid


def encode_chunks_with_bge(
    chunk_texts: List[str],
    embedding_model,
    embedding_tokenizer
) -> List[List[float]]:
    """
    Encodes chunk texts using the BGE-large-en-v1.5 model from retrieval service.
    
    Args:
        chunk_texts: List of text chunks to encode
        embedding_model: The loaded BGE model
        embedding_tokenizer: The loaded BGE tokenizer
        
    Returns:
        List of embedding vectors (each is a list of floats)
    """
    if not embedding_model or not embedding_tokenizer:
        return []
    
    try:
        import torch
        import torch.nn.functional as F
        
        # BGE requires the query instruction prefix, but for documents we don't use it
        inputs = embedding_tokenizer(
            chunk_texts,
            max_length=512,
            padding=True,
            truncation=True,
            return_tensors="pt"
        )
        
        with torch.no_grad():
            outputs = embedding_model(**inputs)
            embeddings = outputs[0][:, 0]  # CLS token
            embeddings = F.normalize(embeddings, p=2, dim=1)
            
        # Convert to list of lists
        return embeddings.tolist()
        
    except Exception as e:
        print(f"[DocumentIndexer] Warning: Failed to generate embeddings: {e}")
        return []


def index_document_chunks(
    db_session: Session,
    document_id: str,
    chunk_records: List[Dict[str, Any]],
    embedding_model=None,
    embedding_tokenizer=None
) -> int:
    """
    Stores document chunks in database with optional embeddings.
    
    Args:
        db_session: SQLModel database session
        document_id: ID of the parent MatterDocument
        chunk_records: List of chunk dicts from chunker.prepare_chunks_for_indexing()
        embedding_model: Optional BGE model for generating embeddings
        embedding_tokenizer: Optional BGE tokenizer
        
    Returns:
        Number of chunks indexed
    """
    if not chunk_records:
        return 0
    
    # Generate embeddings if model is available
    chunk_texts = [rec["chunk_text"] for rec in chunk_records]
    embeddings = []
    
    if embedding_model and embedding_tokenizer:
        embeddings = encode_chunks_with_bge(chunk_texts, embedding_model, embedding_tokenizer)
    
    # Store chunks in database
    indexed_count = 0
    
    for idx, chunk_rec in enumerate(chunk_records):
        embedding_json = None
        if idx < len(embeddings):
            embedding_json = json.dumps(embeddings[idx])
        
        chunk = DocumentChunk(
            id=generate_uuid(),
            document_id=document_id,
            matter_id=chunk_rec["matter_id"],
            firm_id=chunk_rec["firm_id"],
            chunk_index=chunk_rec["chunk_index"],
            chunk_text=chunk_rec["chunk_text"],
            embedding_json=embedding_json,
            created_at=datetime.now(timezone.utc)
        )
        
        db_session.add(chunk)
        indexed_count += 1
    
    db_session.commit()
    return indexed_count


def delete_document_chunks(db_session: Session, document_id: str) -> int:
    """
    Deletes all chunks for a given document (for reindexing or cleanup).
    
    Returns:
        Number of chunks deleted
    """
    chunks = db_session.exec(
        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    ).all()
    
    count = len(chunks)
    for chunk in chunks:
        db_session.delete(chunk)
    
    db_session.commit()
    return count


def reindex_document(
    db_session: Session,
    document: MatterDocument,
    chunk_records: List[Dict[str, Any]],
    embedding_model=None,
    embedding_tokenizer=None
) -> int:
    """
    Reindexes a document by deleting old chunks and creating new ones.
    
    Returns:
        Number of chunks indexed
    """
    delete_document_chunks(db_session, document.id)
    return index_document_chunks(
        db_session,
        document.id,
        chunk_records,
        embedding_model,
        embedding_tokenizer
    )


def get_document_chunk_count(db_session: Session, document_id: str) -> int:
    """Returns the number of chunks indexed for a document."""
    chunks = db_session.exec(
        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    ).all()
    return len(chunks)
