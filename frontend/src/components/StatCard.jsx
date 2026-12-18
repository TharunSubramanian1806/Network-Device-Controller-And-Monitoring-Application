export default function StatCard({
  title,
  value,
  iconClass,
  accentBg = "var(--wlc-primary-soft)",
  accentColor = "var(--wlc-primary)",
}) {
  return (
    <div className="wlc-card wlc-stat-card p-3 h-100">
      <div className="d-flex align-items-center justify-content-between gap-3">
        <div className="min-w-0">
          <div
            className="fw-semibold mb-1 text-truncate"
            style={{ color: "var(--wlc-secondary-text)", fontSize: "0.82rem" }}
          >
            {title}
          </div>
          <div
            className="fw-bold"
            style={{ color: "var(--wlc-heading)", fontSize: "1.7rem", lineHeight: 1.15 }}
          >
            {value}
          </div>
        </div>
        {iconClass && (
          <div
            className="wlc-stat-icon"
            style={{ backgroundColor: accentBg, color: accentColor }}
          >
            <i className={`bi ${iconClass}`} aria-hidden="true" />
          </div>
        )}
      </div>
    </div>
  );
}
