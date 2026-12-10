/**
 * Phase 4 – Document Analysis API client
 *
 * Wraps the four new backend endpoints:
 *   POST /api/v1/matters/{id}/documents/qa
 *   POST /api/v1/documents/{id}/summarize
 *   GET  /api/v1/matters/{id}/documents/extract
 *   GET  /api/v1/matters/{id}/documents/deadlines
 */
import api from "./client";

/**
 * Ask a question about documents uploaded to a matter.
 * @param {string} matterId
 * @param {string} question
 * @param {string} firmId
 * @param {number} topK
 * @returns {Promise<{answer, citations, evidence_count, insufficient}>}
 */
export async function askDocumentQuestion(matterId, question, firmId = "firm_default", topK = 6) {
  const response = await api.post(
    `/matters/${matterId}/documents/qa?firm_id=${encodeURIComponent(firmId)}`,
    { question, top_k: topK }
  );
  return response.data;
}

/**
 * Generate (or fetch cached) summary for a specific document.
 * @param {string} documentId
 * @param {string} firmId
 * @param {boolean} force  Set true to regenerate even if summary exists
 * @returns {Promise<{document_id, title, summary, generated}>}
 */
export async function summarizeDocument(documentId, firmId = "firm_default", force = false) {
  const response = await api.post(
    `/documents/${documentId}/summarize?firm_id=${encodeURIComponent(firmId)}&force=${force}`
  );
  return response.data;
}

/**
 * Extract structured legal information from matter documents.
 * @param {string} matterId
 * @param {string} firmId
 * @param {string|null} documentId  Restrict to one document if provided
 * @returns {Promise<{data: {parties, effective_date, ...}, parse_error}>}
 */
export async function extractLegalInfo(matterId, firmId = "firm_default", documentId = null) {
  const params = new URLSearchParams({ firm_id: firmId });
  if (documentId) params.append("document_id", documentId);
  const response = await api.get(`/matters/${matterId}/documents/extract?${params}`);
  return response.data;
}

/**
 * Identify deadlines and obligations from matter document chunks.
 * @param {string} matterId
 * @param {string} firmId
 * @returns {Promise<{deadlines, obligations, source_passages, message, error}>}
 */
export async function identifyDeadlines(matterId, firmId = "firm_default") {
  const response = await api.get(
    `/matters/${matterId}/documents/deadlines?firm_id=${encodeURIComponent(firmId)}`
  );
  return response.data;
}
