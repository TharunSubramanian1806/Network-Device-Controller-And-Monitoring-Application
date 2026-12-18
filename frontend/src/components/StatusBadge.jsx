const STATUS_STYLES = {
  ONLINE: { cls: "wlc-badge-success", dot: "#2E5734", label: "ONLINE" },
  OFFLINE: { cls: "wlc-badge-danger", dot: "#8D2E28", label: "OFFLINE" },
  UNKNOWN: { cls: "wlc-badge-neutral", dot: "#434841", label: "UNKNOWN" },
  SYNCED: { cls: "wlc-badge-success", dot: "#2E5734", label: "SYNCED" },
  OUT_OF_SYNC: { cls: "wlc-badge-warning", dot: "#7D4E09", label: "OUT_OF_SYNC" },
  DEVICE_UNREACHABLE: {
    cls: "wlc-badge-danger",
    dot: "#8D2E28",
    label: "DEVICE_UNREACHABLE",
  },
};

export default function StatusBadge({ status }) {
  const key = String(status || "UNKNOWN").toUpperCase();
  const cfg = STATUS_STYLES[key] || {
    cls: "wlc-badge-neutral",
    dot: "#434841",
    label: key,
  };

  return (
    <span className={`wlc-badge ${cfg.cls}`}>
      <span className="wlc-status-dot" style={{ backgroundColor: cfg.dot }} />
      {cfg.label}
    </span>
  );
}
