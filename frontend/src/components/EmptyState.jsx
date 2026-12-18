export default function EmptyState({
  title = "No records found",
  description = "No matching data is currently available.",
  action = null,
  iconClass = "bi-inbox",
}) {
  return (
    <div className="text-center py-5 px-3">
      <div
        className="mx-auto mb-3 d-inline-flex align-items-center justify-content-center rounded-circle"
        style={{
          width: "52px",
          height: "52px",
          backgroundColor: "var(--wlc-bg-muted)",
          color: "var(--wlc-heading)",
          border: "1px solid var(--wlc-border)",
          fontSize: "1.35rem",
        }}
      >
        <i className={`bi ${iconClass}`} aria-hidden="true" />
      </div>
      <h6 className="mb-1 fw-semibold" style={{ color: "var(--wlc-heading)" }}>
        {title}
      </h6>
      <p
        className="small mb-3 mx-auto"
        style={{ color: "var(--wlc-secondary-text)", maxWidth: "400px" }}
      >
        {description}
      </p>
      {action}
    </div>
  );
}
