import { Button } from "react-bootstrap";

export default function Topbar({
  title,
  backendConnected,
  backendChecking,
  lastUpdated,
  autoRefreshEnabled,
  onToggleAutoRefresh,
  onToggleMobile,
  onRefresh,
  refreshing,
}) {
  return (
    <header className="wlc-topbar px-3 px-lg-4 py-3">
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div className="d-flex align-items-center gap-3">
          <Button
            variant="light"
            className="d-lg-none border px-2 py-1"
            onClick={onToggleMobile}
            aria-label="Open navigation menu"
          >
            <i className="bi bi-list fs-5" aria-hidden="true" />
          </Button>
          <h1 className="h5 mb-0 fw-semibold" style={{ color: "var(--wlc-heading)" }}>
            {title}
          </h1>
        </div>

        <div className="d-flex flex-wrap align-items-center gap-2 gap-md-3">
          {lastUpdated && (
            <span
              className="d-none d-md-inline-flex align-items-center gap-1 fw-medium"
              style={{ color: "var(--wlc-secondary-text)", fontSize: "0.82rem" }}
            >
              <i className="bi bi-clock" aria-hidden="true" />
              {lastUpdated.toLocaleTimeString()}
            </span>
          )}

          <Button
            variant="light"
            size="sm"
            className="d-inline-flex align-items-center gap-1"
            onClick={onToggleAutoRefresh}
            title="Toggle automatic 12-second UI refresh"
            style={{ fontSize: "0.8rem" }}
          >
            <i
              className={`bi ${
                autoRefreshEnabled ? "bi-pause-circle-fill" : "bi-play-circle-fill"
              }`}
              style={{
                color: autoRefreshEnabled ? "var(--wlc-primary)" : "var(--wlc-secondary-text)",
              }}
              aria-hidden="true"
            />
            <span>{autoRefreshEnabled ? "Auto: 12s" : "Auto: Paused"}</span>
          </Button>

          <span
            className={`wlc-badge ${
              backendConnected ? "wlc-badge-success" : "wlc-badge-danger"
            }`}
            title={
              backendConnected
                ? "FastAPI controller connected"
                : "Cannot reach controller backend"
            }
          >
            <i
              className={`bi ${backendConnected ? "bi-wifi" : "bi-wifi-off"}`}
              aria-hidden="true"
            />
            {backendChecking && !lastUpdated
              ? "Checking..."
              : backendConnected
              ? "Connected"
              : "Disconnected"}
          </span>

          <Button
            variant="outline-primary"
            size="sm"
            onClick={onRefresh}
            disabled={refreshing}
            className="d-inline-flex align-items-center gap-1"
          >
            <i className="bi bi-arrow-clockwise" aria-hidden="true" />
            <span className="d-none d-sm-inline">Refresh</span>
          </Button>
        </div>
      </div>
    </header>
  );
}
