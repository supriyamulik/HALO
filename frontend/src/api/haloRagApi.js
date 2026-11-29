/**
 * frontend/src/api/haloRagApi.js
 * ────────────────────────────────
 * Client library for the HALO (Nyaya Sahayak) Legal RAG & Verification Engine.
 * Connects directly to the backend service running on http://localhost:8005.
 */

const API_BASE_URL = import.meta.env.VITE_HALO_RAG_API_URL || "http://localhost:8005";

/**
 * @typedef {Object} Claim
 * @property {string} claim_id
 * @property {string} claim_text
 * @property {"SUPPORTED" | "FLAGGED"} status
 * @property {string} passage_id
 * @property {number} tier_passed
 */

/**
 * @typedef {Object} Passage
 * @property {string} passage_id
 * @property {string} source
 * @property {string} section
 * @property {string} heading
 * @property {string} text
 * @property {number} relevance_score
 * @property {string} pdf_url
 * @property {string} pdf_filename
 */

/**
 * @typedef {Object} QueryResponse
 * @property {string} query_id
 * @property {string} query
 * @property {string} answer
 * @property {boolean} is_authoritative
 * @property {boolean} fail_closed
 * @property {number} confidence_score
 * @property {"LOCAL_RAG" | "GOOGLE_SEARCH" | "OUT_OF_CORPUS_OFFLINE" | "LOCAL_RAG_REFUSAL" | "REJECTED_NON_LEGAL"} source_type
 * @property {string} source_provider
 * @property {number} source_score
 * @property {number} citations_count
 * @property {Claim[]} claims
 * @property {Passage[]} retrieved_passages
 * @property {Object} retrieval_metadata
 * @property {Object} verification_summary
 */

/**
 * Submits a legal query to the HALO RAG & neuro-symbolic verification engine.
 * @param {string} query
 * @param {string} [sessionId]
 * @returns {Promise<QueryResponse>}
 */
export async function askHalo(query, sessionId) {
  const url = `${API_BASE_URL}/api/query`;
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      query: query.trim(),
      session_id: sessionId || undefined,
    }),
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`HALO RAG API error (${response.status}): ${errorText || response.statusText}`);
  }

  return response.json();
}

/**
 * Fetches all saved legal research chat session previews.
 */
export async function getChatHistory() {
  const response = await fetch(`${API_BASE_URL}/api/history`);
  if (!response.ok) {
    throw new Error(`Failed to fetch history: ${response.status}`);
  }
  return response.json();
}

/**
 * Fetches full message sequence for a specific session.
 * @param {string} sessionId
 */
export async function getSessionHistory(sessionId) {
  const response = await fetch(`${API_BASE_URL}/api/history/${encodeURIComponent(sessionId)}`);
  if (!response.ok) {
    throw new Error(`Failed to fetch session history: ${response.status}`);
  }
  return response.json();
}

/**
 * Deletes a chat session from persistent storage.
 * @param {string} sessionId
 */
export async function deleteSession(sessionId) {
  const response = await fetch(`${API_BASE_URL}/api/history/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(`Failed to delete session: ${response.status}`);
  }
  return response.json();
}

/**
 * Fetches active legal corpus statistics (12,223 passages).
 */
export async function getCorpusStats() {
  const response = await fetch(`${API_BASE_URL}/api/stats`);
  if (!response.ok) {
    throw new Error(`Failed to fetch corpus stats: ${response.status}`);
  }
  return response.json();
}

/**
 * Resolves the URL to view an authentic Gazette or judgment PDF inline.
 * @param {string} passageId
 */
export function getPdfUrl(passageId) {
  return `${API_BASE_URL}/api/pdf/view?passage_id=${encodeURIComponent(passageId || "")}`;
}
