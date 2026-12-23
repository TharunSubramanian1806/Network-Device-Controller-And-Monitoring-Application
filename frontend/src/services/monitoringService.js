import apiClient from "./api";

export async function getControllerHealth() {
  const { data } = await apiClient.get("/health", { baseURL: "" });
  return data;
}

export async function getMonitoringSummary() {
  const { data } = await apiClient.get("/summary");
  return data;
}

export async function getDeviceStatus(deviceId) {
  const { data } = await apiClient.get(`/devices/${deviceId}/status`);
  return data;
}

export async function checkDeviceHealth(deviceId) {
  const { data } = await apiClient.post(`/devices/${deviceId}/health-check`);
  return data;
}

export async function getDeviceHistory(deviceId, { limit = 100, offset = 0 } = {}) {
  const { data } = await apiClient.get(`/devices/${deviceId}/history`, {
    params: { limit, offset },
  });
  return data;
}
