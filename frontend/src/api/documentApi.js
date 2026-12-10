/**
 * src/api/documentApi.js
 * ───────────────────────
 * API client for Document Intelligence (Phase 2).
 * Endpoints:
 *   POST /matters/{matterId}/documents/upload
 *   GET  /matters/{matterId}/documents
 *   GET  /documents/{documentId}/text
 */

import axios from "axios";

const api = axios.create({
  baseURL: "/api/v1",
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    const data = err?.response?.data;
    const msg =
      data?.detail?.message ||
      (typeof data?.detail === "string" ? data.detail : "") ||
      data?.message ||
      err.message;
    return Promise.reject(new Error(msg || "Document API request failed."));
  }
);

/**
 * Upload a document (PDF, DOCX, PNG, JPG) for a matter.
 * @param {string} matterId
 * @param {File} file - Browser File object
 * @param {function} onProgress - Optional (percentComplete) => void callback
 * @returns {Promise<Object>} DocumentUploadResponse
 */
export async function uploadDocument(matterId, file, onProgress) {
  const formData = new FormData();
  formData.append("file", file);

  const config = {
    headers: { "Content-Type": "multipart/form-data" },
    params: { firm_id: "firm_default" },
  };

  if (onProgress) {
    config.onUploadProgress = (progressEvent) => {
      const percentCompleted = Math.round(
        (progressEvent.loaded * 100) / progressEvent.total
      );
      onProgress(percentCompleted);
    };
  }

  const { data } = await api.post(
    `/matters/${matterId}/documents/upload`,
    formData,
    config
  );
  return data;
}

/**
 * List all documents for a matter.
 * @param {string} matterId
 * @returns {Promise<Array>} Array of DocumentListItem
 */
export async function listDocuments(matterId) {
  const { data } = await api.get(`/matters/${matterId}/documents`, {
    params: { firm_id: "firm_default" },
  });
  return data;
}

/**
 * Retrieve full extracted text for a document.
 * @param {string} documentId
 * @returns {Promise<Object>} DocumentTextResponse
 */
export async function getDocumentText(documentId) {
  const { data } = await api.get(`/documents/${documentId}/text`, {
    params: { firm_id: "firm_default" },
  });
  return data;
}
