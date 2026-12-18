import apiClient from "./api";

export async function getControllerHealth() {
  const { data } = await apiClient.get("/health");
  return data;
}

export async function getMonitoringSummary() {
  const { data } = await apiClient.get("/api/summary");
  return data;
}

export async function getDeviceStatus(deviceId) {
  const { data } = await apiClient.get(`/api/devices/${deviceId}/status`);
  return data;
}

export async function getDeviceHistory(deviceId, { limit = 100, offset = 0 } = {}) {
  const { data } = await apiClient.get(`/api/devices/${deviceId}/history`, {
    params: { limit, offset },
  });
  return data;
}
