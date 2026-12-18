import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Col, ProgressBar, Row } from "react-bootstrap";
import { Link, useOutletContext } from "react-router-dom";
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import DataTable from "../components/DataTable";
import EmptyState from "../components/EmptyState";
import LoadingSpinner from "../components/LoadingSpinner";
import StatCard from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import { listDevices } from "../services/deviceService";
import { listEvents } from "../services/eventService";
import { getDeviceStatus, getMonitoringSummary } from "../services/monitoringService";
import { getErrorTitle, parseApiError } from "../utils/errorHandler";
import { formatRelativeTime, formatTimestamp } from "../utils/formatters";
import { showError } from "../utils/sweetAlert";

export default function Dashboard() {
  const { refreshTrigger, isAutoRefreshTick, triggerRefresh, healthInfo, markRefreshed } =
    useOutletContext();
  const [summary, setSummary] = useState(null);
  const [devices, setDevices] = useState([]);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);

  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);

  const loadDashboard = useCallback(
    async ({ silent = false } = {}) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      if (!silent || !hasLoadedRef.current) {
        setLoading(true);
      }

      try {
        const [summaryData, devicesData, recentEventsData] = await Promise.all([
          getMonitoringSummary(),
          listDevices(),
          listEvents({ limit: 5, offset: 0 }),
        ]);

        const devList = devicesData.devices || [];
        const statusResults = await Promise.all(
          devList.map(async (dev) => {
            try {
              return await getDeviceStatus(dev.device_id);
            } catch {
              return null;
            }
          })
        );

        const mergedDevices = devList.map((dev, idx) => {
          const st = statusResults[idx];
          return {
            ...dev,
            status: st?.status ?? dev.status,
            consecutive_failures: st?.consecutive_failures ?? dev.consecutive_failures,
            last_heartbeat: st?.last_heartbeat ?? dev.last_heartbeat,
            last_status_change: st?.last_status_change ?? null,
          };
        });

        setSummary(summaryData);
        setDevices(mergedDevices);
        setEvents(recentEventsData.events || []);
        hasLoadedRef.current = true;
        markRefreshed?.();
      } catch (err) {
        if (!silent) {
          const parsed = err.parsedError || parseApiError(err);
          showError(getErrorTitle(parsed), parsed.message);
        }
      } finally {
        inFlightRef.current = false;
        setLoading(false);
      }
    },
    [markRefreshed]
  );

  useEffect(() => {
    const silent = refreshTrigger > 0 && isAutoRefreshTick;
    loadDashboard({ silent: silent || !hasLoadedRef.current });
  }, [loadDashboard, refreshTrigger, isAutoRefreshTick]);

  const deviceNameMap = useMemo(() => {
    const map = {};
    devices.forEach((d) => {
      map[d.device_id] = d.device_name;
    });
    return map;
  }, [devices]);

  const total = summary?.total_devices ?? 0;
  const online = summary?.online ?? 0;
  const offline = summary?.offline ?? 0;
  const unknown = summary?.unknown ?? 0;
  const synced = summary?.synced ?? 0;
  const outOfSync = summary?.out_of_sync ?? 0;
  const unreachable = summary?.device_unreachable ?? 0;

  const pct = (count) => (total > 0 ? Math.round((count / total) * 100) : 0);

  const healthChartData = [
    { name: "Online", value: online, color: "#2E5734" },
    { name: "Offline", value: offline, color: "#8D2E28" },
    ...(unknown > 0 ? [{ name: "Unknown", value: unknown, color: "#555B52" }] : []),
  ].filter((item) => item.value > 0);

  const apColumns = [
    {
      key: "device_name",
      label: "Access Point",
      render: (row) => (
        <div>
          <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
            {row.device_name}
          </span>
          <div className="small font-mono" style={{ color: "var(--wlc-secondary-text)" }}>
            {row.device_uid || `#${row.device_id}`}
          </div>
        </div>
      ),
    },
    {
      key: "management_ip",
      label: "Management IP",
      render: (row) => (
        <span className="font-mono small fw-medium" style={{ color: "var(--wlc-heading)" }}>
          {row.management_ip}:{row.grpc_port}
        </span>
      ),
    },
    {
      key: "device_type",
      label: "Device Type",
      render: (row) => <span>{row.device_type || "—"}</span>,
    },
    {
      key: "location",
      label: "Location",
      render: (row) => <span>{row.location || "—"}</span>,
    },
    {
      key: "status",
      label: "Health Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "consecutive_failures",
      label: "Failures",
      render: (row) => (
        <span
          className={`wlc-badge ${
            row.consecutive_failures > 0 ? "wlc-badge-danger" : "wlc-badge-neutral"
          }`}
        >
          {row.consecutive_failures ?? 0}
        </span>
      ),
    },
    {
      key: "last_heartbeat",
      label: "Last Echo",
      render: (row) => (
        <span
          className="small fw-medium"
          style={{ color: "var(--wlc-body)" }}
          title={formatTimestamp(row.last_heartbeat)}
        >
          {formatRelativeTime(row.last_heartbeat)}
        </span>
      ),
    },
    {
      key: "last_status_change",
      label: "Last Change",
      render: (row) => (
        <span
          className="small fw-medium"
          style={{ color: "var(--wlc-body)" }}
          title={formatTimestamp(row.last_status_change)}
        >
          {row.last_status_change ? formatRelativeTime(row.last_status_change) : "—"}
        </span>
      ),
    },
    {
      key: "sync_status",
      label: "Config Sync",
      render: (row) => <StatusBadge status={row.sync_status} />,
    },
  ];

  return (
    <div className="d-flex flex-column gap-4">
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-2">
        <h2 className="h5 mb-0">Network Overview</h2>
        <Button
          variant="primary"
          size="sm"
          className="d-inline-flex align-items-center gap-2"
          onClick={triggerRefresh}
          disabled={loading}
        >
          <i className="bi bi-arrow-clockwise" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      {/* 5 Summary KPI Cards */}
      <Row className="row-cols-1 row-cols-sm-2 row-cols-md-3 row-cols-xl-5 g-3">
        <Col>
          <StatCard
            title="Total Access Points"
            value={total}
            iconClass="bi-router"
            accentBg="#DDE6DA"
            accentColor="#3D523A"
          />
        </Col>
        <Col>
          <StatCard
            title="Online Access Points"
            value={online}
            iconClass="bi-check-circle"
            accentBg="#DCE9DC"
            accentColor="#2E5734"
          />
        </Col>
        <Col>
          <StatCard
            title="Offline Access Points"
            value={offline}
            iconClass="bi-x-circle"
            accentBg="#F2DAD8"
            accentColor="#8D2E28"
          />
        </Col>
        <Col>
          <StatCard
            title="Unknown Status"
            value={unknown}
            iconClass="bi-question-circle"
            accentBg="#E4DDD0"
            accentColor="#434841"
          />
        </Col>
        <Col>
          <StatCard
            title="Configuration Sync"
            value={`${synced} / ${total}`}
            iconClass="bi-arrow-repeat"
            accentBg="#F2E4C8"
            accentColor="#7D4E09"
          />
        </Col>
      </Row>

      {/* Upper Row: Health Distribution + Config Sync + Recent Events */}
      <Row className="g-4">
        <Col xs={12} lg={4}>
          <div className="wlc-card h-100 d-flex flex-column">
            <div className="wlc-card-header d-flex align-items-center justify-content-between">
              <h6 className="mb-0">AP Health Distribution</h6>
              <span className="small fw-semibold" style={{ color: "var(--wlc-secondary-text)" }}>
                {total} total
              </span>
            </div>
            <div className="p-3 flex-grow-1 d-flex align-items-center justify-content-center">
              {loading && !summary ? (
                <LoadingSpinner label="Loading health chart..." />
              ) : healthChartData.length === 0 ? (
                <EmptyState
                  title="No APs Registered"
                  description="Add Access Points in Access Points management to view live health metrics."
                  iconClass="bi-router"
                />
              ) : (
                <div style={{ width: "100%", height: 225 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={healthChartData}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="46%"
                        innerRadius={52}
                        outerRadius={78}
                        paddingAngle={3}
                      >
                        {healthChartData.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#FAF7F0",
                          borderColor: "#D4CCBD",
                          borderRadius: "10px",
                          color: "#29382E",
                        }}
                      />
                      <Legend
                        verticalAlign="bottom"
                        height={32}
                        wrapperStyle={{ color: "#29382E", fontSize: "13px", fontWeight: 500 }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
            <div
              className="px-3 py-2 border-top d-flex flex-wrap align-items-center justify-content-between gap-2 small"
              style={{
                borderColor: "var(--wlc-border)",
                backgroundColor: "var(--wlc-bg-table-head)",
                color: "var(--wlc-heading)",
              }}
            >
              <span>
                <i className="bi bi-database me-1" aria-hidden="true" />
                Database: <strong>{healthInfo?.database || "unknown"}</strong>
              </span>
              <span>
                <i className="bi bi-activity me-1" aria-hidden="true" />
                Monitor: <strong>{healthInfo?.health_monitor || "unknown"}</strong>
              </span>
            </div>
          </div>
        </Col>

        <Col xs={12} lg={4}>
          <div className="wlc-card h-100 d-flex flex-column">
            <div className="wlc-card-header d-flex align-items-center justify-content-between">
              <h6 className="mb-0">Configuration Synchronization</h6>
              <span className="wlc-badge wlc-badge-info">
                {synced}/{total} Synced
              </span>
            </div>
            <div className="p-4 d-flex flex-column gap-4 flex-grow-1 justify-content-center">
              <div>
                <div className="d-flex justify-content-between small mb-1">
                  <span className="fw-semibold" style={{ color: "var(--wlc-online)" }}>
                    SYNCED
                  </span>
                  <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                    {synced} / {total} ({pct(synced)}%)
                  </span>
                </div>
                <ProgressBar className="rounded-pill" style={{ height: "10px" }}>
                  <ProgressBar now={pct(synced)} style={{ backgroundColor: "var(--wlc-online)" }} />
                </ProgressBar>
              </div>

              <div>
                <div className="d-flex justify-content-between small mb-1">
                  <span className="fw-semibold" style={{ color: "var(--wlc-warning)" }}>
                    OUT_OF_SYNC
                  </span>
                  <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                    {outOfSync} / {total} ({pct(outOfSync)}%)
                  </span>
                </div>
                <ProgressBar className="rounded-pill" style={{ height: "10px" }}>
                  <ProgressBar now={pct(outOfSync)} style={{ backgroundColor: "#A66A12" }} />
                </ProgressBar>
              </div>

              <div>
                <div className="d-flex justify-content-between small mb-1">
                  <span className="fw-semibold" style={{ color: "var(--wlc-offline)" }}>
                    DEVICE_UNREACHABLE
                  </span>
                  <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                    {unreachable} / {total} ({pct(unreachable)}%)
                  </span>
                </div>
                <ProgressBar className="rounded-pill" style={{ height: "10px" }}>
                  <ProgressBar
                    now={pct(unreachable)}
                    style={{ backgroundColor: "var(--wlc-offline)" }}
                  />
                </ProgressBar>
              </div>
            </div>
          </div>
        </Col>

        {/* Moved Up: Recent Events Card */}
        <Col xs={12} lg={4}>
          <div className="wlc-card h-100 d-flex flex-column">
            <div className="wlc-card-header d-flex align-items-center justify-content-between">
              <h6 className="mb-0">Recent Events</h6>
              <Link
                to="/events"
                className="small text-decoration-none fw-semibold d-inline-flex align-items-center gap-1"
              >
                View All <i className="bi bi-arrow-right" aria-hidden="true" />
              </Link>
            </div>
            <div className="p-0 flex-grow-1">
              {loading && events.length === 0 ? (
                <LoadingSpinner label="Loading events..." />
              ) : events.length === 0 ? (
                <EmptyState
                  title="No Events Recorded"
                  description="Controller and device audit events will appear here."
                  iconClass="bi-journal-text"
                />
              ) : (
                <div className="list-group list-group-flush">
                  {events.map((ev) => {
                    const devLabel = ev.device_id
                      ? deviceNameMap[ev.device_id] || `Device #${ev.device_id}`
                      : "Controller";
                    return (
                      <div
                        key={ev.event_id}
                        className="list-group-item border-bottom px-3 py-2"
                        style={{ borderColor: "var(--wlc-border)" }}
                      >
                        <div className="d-flex flex-wrap justify-content-between align-items-center gap-1 mb-1">
                          <div className="d-flex align-items-center gap-2">
                            <span className="wlc-badge wlc-badge-info">{ev.event_type}</span>
                            <span
                              className="small fw-semibold"
                              style={{ color: "var(--wlc-heading)" }}
                            >
                              {devLabel}
                            </span>
                          </div>
                          <span
                            className="fw-medium"
                            style={{ color: "var(--wlc-secondary-text)", fontSize: "0.78rem" }}
                            title={formatTimestamp(ev.created_at)}
                          >
                            {formatRelativeTime(ev.created_at)}
                          </span>
                        </div>
                        <div
                          className="small"
                          style={{
                            color: "var(--wlc-body)",
                            lineHeight: 1.45,
                            wordBreak: "break-word",
                          }}
                        >
                          {ev.message}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </Col>
      </Row>

      {/* Full-Width Read-Only Access Point Health & Status Table */}
      <Row className="g-4">
        <Col xs={12}>
          <div className="wlc-card">
            <div className="wlc-card-header d-flex flex-wrap align-items-center justify-content-between gap-2">
              <h6 className="mb-0">Access Point Health &amp; Status</h6>
              <span className="small fw-semibold" style={{ color: "var(--wlc-secondary-text)" }}>
                {devices.length} registered
              </span>
            </div>

            <DataTable
              columns={apColumns}
              data={devices}
              keyField="device_id"
              loading={loading && devices.length === 0}
              emptyTitle="No Access Points Registered"
              emptyDescription="Onboard an Access Point in the Access Points section."
            />
          </div>
        </Col>
      </Row>
    </div>
  );
}
