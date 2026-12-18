import axios from "axios";
import { parseApiError } from "../utils/errorHandler";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || "http://localhost:8000";

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 12000,
  headers: {
    "Content-Type": "application/json",
    Accept: "application/json",
  },
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    error.parsedError = parseApiError(error);
    return Promise.reject(error);
  }
);

export default apiClient;
