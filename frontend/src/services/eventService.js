import apiClient from "./api";

export async function listEvents({ deviceId, eventType, limit = 100, offset = 0 } = {}) {
  const params = { limit, offset };
  if (deviceId) {
    params.device_id = Number(deviceId);
  }
  if (eventType) {
    params.event_type = eventType;
  }
  const { data } = await apiClient.get("/api/events", { params });
  return data;
}
