import axios from 'axios';

const API_BASE = import.meta.env.VITE_HALO_RAG_API_URL || 'http://localhost:8005';

const api = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json'
  },
  timeout: 120000
});

export default api;
