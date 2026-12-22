import apiClient from "./api";

export async function getConfiguration(deviceId) {
  const { data } = await apiClient.get(`/devices/${deviceId}/configuration`);
  return data;
}

export async function updateConfiguration(deviceId, payload) {
  const { data } = await apiClient.put(`/devices/${deviceId}/configuration`, payload);
  return data;
}
