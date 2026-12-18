import apiClient from "./api";

export async function getConfiguration(deviceId) {
  const { data } = await apiClient.get(`/api/devices/${deviceId}/configuration`);
  return data;
}

export async function updateConfiguration(deviceId, payload) {
  const { data } = await apiClient.put(`/api/devices/${deviceId}/configuration`, payload);
  return data;
}
