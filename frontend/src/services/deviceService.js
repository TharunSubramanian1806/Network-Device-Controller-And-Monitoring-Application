import apiClient from "./api";

export async function listDevices() {
  const { data } = await apiClient.get("/devices");
  return data;
}

export async function getDevice(deviceId) {
  const { data } = await apiClient.get(`/devices/${deviceId}`);
  return data;
}

export async function onboardDevice({ management_ip, grpc_port }) {
  const payload = { management_ip: management_ip.trim() };
  if (grpc_port !== undefined && grpc_port !== null && String(grpc_port).trim() !== "") {
    payload.grpc_port = Number(grpc_port);
  }
  const { data } = await apiClient.post("/devices", payload);
  return data;
}

export async function updateDevice(deviceId, payload) {
  const { data } = await apiClient.put(`/devices/${deviceId}`, payload);
  return data;
}

export async function deleteDevice(deviceId) {
  const { data } = await apiClient.delete(`/devices/${deviceId}`);
  return data;
}
