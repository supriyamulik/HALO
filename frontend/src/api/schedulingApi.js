/**
 * Phase 5: Smart Calendar Scheduling API Client
 * ==============================================
 * API calls for natural language event scheduling with confirmation workflow.
 */

import api from './client';

/**
 * Parse natural language scheduling request
 * Returns confirmation details without creating the event
 */
export const parseScheduleRequest = async (matterId, naturalLanguage, firmId = 'firm_default') => {
  const response = await api.post(`/matters/${matterId}/calendar/schedule`, {
    natural_language: naturalLanguage,
    matter_id: matterId,
    current_datetime_iso: null, // Let backend use actual current time
  }, {
    params: { firm_id: firmId }
  });
  return response.data;
};

/**
 * Confirm and create calendar event from parsed details
 * Should only be called after explicit user confirmation
 */
export const confirmSchedule = async (parsedDetails, matterId = null, firmId = 'firm_default') => {
  const response = await api.post('/calendar/confirm-schedule', {
    parsed_details: parsedDetails,
    matter_id: matterId,
  }, {
    params: { firm_id: firmId }
  });
  return response.data;
};

/**
 * List calendar events (reused from existing API)
 */
export const listEvents = async (params = {}) => {
  const response = await api.get('/events', { params });
  return response.data;
};
