import { Spinner } from "react-bootstrap";

export default function LoadingSpinner({ label = "Loading..." }) {
  return (
    <div className="d-flex flex-column align-items-center justify-content-center py-5 text-center">
      <Spinner
        animation="border"
        className="mb-3"
        style={{ color: "var(--wlc-primary)" }}
      />
      <div className="small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
        {label}
      </div>
    </div>
  );
}
