import Swal from "sweetalert2";

const THEME_DEFAULTS = {
  background: "#FAF7F0",
  color: "#343A34",
  confirmButtonColor: "#657B61",
  cancelButtonColor: "#555B52",
  customClass: {
    popup: "embedwlc-swal-popup",
    title: "embedwlc-swal-title",
    htmlContainer: "embedwlc-swal-html",
    confirmButton: "btn btn-primary px-4",
    cancelButton: "btn btn-light border px-4 ms-2",
  },
  buttonsStyling: false,
};

export function showSuccess(title, text = "") {
  return Swal.fire({
    ...THEME_DEFAULTS,
    icon: "success",
    iconColor: "#2E5734",
    title,
    text,
    confirmButtonText: "OK",
  });
}

export function showError(title, text = "") {
  return Swal.fire({
    ...THEME_DEFAULTS,
    icon: "error",
    iconColor: "#8D2E28",
    title,
    text,
    confirmButtonText: "Close",
  });
}

export function showWarning(title, text = "") {
  return Swal.fire({
    ...THEME_DEFAULTS,
    icon: "warning",
    iconColor: "#7D4E09",
    title,
    text,
    confirmButtonText: "Understood",
  });
}

export async function showConfirmation({
  title = "Confirm Action",
  text = "Are you sure you want to proceed?",
  confirmButtonText = "Confirm",
  cancelButtonText = "Cancel",
  isDanger = true,
} = {}) {
  const result = await Swal.fire({
    ...THEME_DEFAULTS,
    icon: "warning",
    iconColor: isDanger ? "#8D2E28" : "#7D4E09",
    title,
    text,
    showCancelButton: true,
    confirmButtonText,
    cancelButtonText,
    reverseButtons: true,
    customClass: {
      ...THEME_DEFAULTS.customClass,
      confirmButton: isDanger ? "btn btn-danger px-4 ms-2" : "btn btn-primary px-4 ms-2",
      cancelButton: "btn btn-light border px-4",
    },
  });
  return Boolean(result.isConfirmed);
}

export function showLoading(
  title = "Processing...",
  text = "Please wait while the controller completes this operation."
) {
  return Swal.fire({
    ...THEME_DEFAULTS,
    title,
    text,
    allowOutsideClick: false,
    allowEscapeKey: false,
    showConfirmButton: false,
    didOpen: () => {
      Swal.showLoading();
    },
  });
}

export function closeLoading() {
  if (Swal.isVisible()) {
    Swal.close();
  }
}
