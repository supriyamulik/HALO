"""
Document Chunking Service for RAG
==================================
Splits extracted document text into overlapping semantic chunks suitable
for retrieval and embedding.
"""

from typing import List, Dict, Any
import re


DEFAULT_CHUNK_SIZE = 1000  # characters
DEFAULT_OVERLAP = 200  # characters


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP
) -> List[str]:
    """
    Splits text into overlapping chunks at sentence boundaries.
    
    Strategy:
    - Tries to split at sentence boundaries (. ! ?) to preserve semantic meaning
    - Falls back to word boundaries if sentences are too long
    - Maintains overlap between chunks for context continuity
    - Filters out very short chunks (< 50 chars)
    
    Args:
        text: The full document text to chunk
        chunk_size: Target size for each chunk in characters
        overlap: Overlap size between consecutive chunks
        
    Returns:
        List of text chunks, each roughly chunk_size characters
    """
    if not text or not text.strip():
        return []
    
    text = text.strip()
    
    # If text is smaller than chunk_size, return as single chunk
    if len(text) <= chunk_size:
        return [text]
    
    # Split into sentences first
    sentence_pattern = r'(?<=[.!?])\s+(?=[A-Z])'
    sentences = re.split(sentence_pattern, text)
    
    chunks = []
    current_chunk = ""
    
    for sentence in sentences:
        # If adding this sentence exceeds chunk_size, finalize current chunk
        if len(current_chunk) + len(sentence) > chunk_size and current_chunk:
            chunks.append(current_chunk.strip())
            
            # Start next chunk with overlap from end of previous chunk
            overlap_text = current_chunk[-overlap:] if len(current_chunk) > overlap else current_chunk
            current_chunk = overlap_text + " " + sentence
        else:
            current_chunk += " " + sentence if current_chunk else sentence
    
    # Add remaining chunk
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    # Filter out very short chunks (noise)
    MIN_CHUNK_LENGTH = 50
    chunks = [c for c in chunks if len(c) >= MIN_CHUNK_LENGTH]
    
    return chunks


def prepare_chunks_for_indexing(
    document_id: str,
    matter_id: str,
    firm_id: str,
    extracted_text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP
) -> List[Dict[str, Any]]:
    """
    Prepares document chunks with metadata for database storage.
    
    Returns list of chunk records ready for insertion:
    [
        {
            "document_id": "...",
            "matter_id": "...",
            "firm_id": "...",
            "chunk_index": 0,
            "chunk_text": "..."
        },
        ...
    ]
    """
    text_chunks = chunk_text(extracted_text, chunk_size=chunk_size, overlap=overlap)
    
    chunk_records = []
    for idx, text_content in enumerate(text_chunks):
        chunk_records.append({
            "document_id": document_id,
            "matter_id": matter_id,
            "firm_id": firm_id,
            "chunk_index": idx,
            "chunk_text": text_content
        })
    
    return chunk_records
