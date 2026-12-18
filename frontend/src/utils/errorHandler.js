/**
 * Centralized API error parser matching FastAPI's ErrorResponseModel:
 * { error: string, message: string, details?: object }
 */
export function parseApiError(err, fallbackMessage = "An unexpected error occurred.") {
  if (!err) {
    return {
      status: null,
      code: "UNKNOWN_ERROR",
      message: fallbackMessage,
      details: null,
      isNetworkError: false,
    };
  }

  // Timeout or unreachable backend (no HTTP response received)
  if (!err.response) {
    const isTimeout = err.code === "ECONNABORTED";
    return {
      status: null,
      code: isTimeout ? "REQUEST_TIMEOUT" : "BACKEND_UNREACHABLE",
      message: isTimeout
        ? "The controller took too long to respond. Please check device reachability and retry."
        : "Cannot connect to the WLC controller backend. Ensure the FastAPI server is running on port 8000.",
      details: null,
      isNetworkError: true,
    };
  }

  const { status, data } = err.response;
  const code = data?.error || `HTTP_${status}`;
  let message = data?.message || data?.detail || fallbackMessage;

  if (code === "VALIDATION_ERROR" && Array.isArray(data?.details?.issues) && data.details.issues.length > 0) {
    const issueSummary = data.details.issues
      .map((item) => `${item.field}: ${item.message}`)
      .join(" | ");
    message = `${message} (${issueSummary})`;
  } else if (status === 404 && !data?.message) {
    message = "The requested resource was not found on the controller.";
  } else if (status === 409 && !data?.message) {
    message = "Conflict: a duplicate record or resource constraint prevented this action.";
  } else if (status === 503 && !data?.message) {
    message = "Target AP device is currently unreachable over gRPC.";
  } else if (status >= 500 && !data?.message) {
    message = "Internal controller error. Please check controller logs.";
  }

  return {
    status,
    code,
    message,
    details: data?.details || null,
    isNetworkError: false,
  };
}

export function getErrorTitle(parsedError) {
  switch (parsedError.code) {
    case "BACKEND_UNREACHABLE":
      return "Controller Unavailable";
    case "REQUEST_TIMEOUT":
      return "Request Timed Out";
    case "DEVICE_ALREADY_EXISTS":
      return "Duplicate Device";
    case "DEVICE_UNREACHABLE":
      return "Access Point Unreachable";
    case "INVALID_DEVICE_RESPONSE":
      return "Invalid Device Response";
    case "CONFIGURATION_VALIDATION_ERROR":
    case "VALIDATION_ERROR":
      return "Validation Error";
    case "CONFIGURATION_DELIVERY_FAILED":
      return "Configuration Delivery Failed";
    case "IMMUTABLE_FIELD":
      return "Immutable Field";
    case "DEVICE_NOT_FOUND":
    case "CONFIGURATION_NOT_FOUND":
      return "Resource Not Found";
    default:
      return "Request Failed";
  }
}
