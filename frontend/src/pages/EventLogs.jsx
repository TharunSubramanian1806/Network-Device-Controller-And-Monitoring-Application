import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Col, Form, InputGroup, Nav, Row, Tab } from "react-bootstrap";
import { useOutletContext, useSearchParams } from "react-router-dom";
import DataTable from "../components/DataTable";
import PaginationBar from "../components/PaginationBar";
import StatusBadge from "../components/StatusBadge";
import { listDevices } from "../services/deviceService";
import { listEvents } from "../services/eventService";
import { getDeviceHistory } from "../services/monitoringService";
import { getErrorTitle, parseApiError } from "../utils/errorHandler";
import { formatTimestamp } from "../utils/formatters";
import { showError } from "../utils/sweetAlert";

const PAGE_SIZE = 10;

function getEventBadgeClass(eventType) {
  if (!eventType) return "wlc-badge-neutral";
  if (eventType.includes("FAILED") || eventType.includes("DELETED")) return "wlc-badge-danger";
  if (
    eventType.includes("APPLIED") ||
    eventType.includes("RESYNCED") ||
    eventType.includes("ONBOARDED")
  ) {
    return "wlc-badge-success";
  }
  if (eventType.includes("STATUS_CHANGE") || eventType.includes("UPDATED")) {
    return "wlc-badge-warning";
  }
  return "wlc-badge-info";
}

export default function EventLogs() {
  const { refreshTrigger, isAutoRefreshTick, markRefreshed } = useOutletContext();
  const [searchParams] = useSearchParams();

  const initialDeviceId = searchParams.get("deviceId") || "";
  const initialTab = searchParams.get("tab") === "history" ? "history" : "events";

  const [activeTab, setActiveTab] = useState(initialTab);
  const [devices, setDevices] = useState([]);
  const [events, setEvents] = useState([]);
  const [loadingEvents, setLoadingEvents] = useState(true);

  const inFlightEventsRef = useRef(false);
  const hasLoadedEventsRef = useRef(false);
  const inFlightHistoryRef = useRef(false);
  const hasLoadedHistoryRef = useRef(false);

  const [search, setSearch] = useState("");
  const [deviceFilter, setDeviceFilter] = useState(initialDeviceId);
  const [typeFilter, setTypeFilter] = useState("");
  const [sortOrder, setSortOrder] = useState("desc");
  const [eventsPage, setEventsPage] = useState(1);

  const [historyDeviceId, setHistoryDeviceId] = useState(initialDeviceId);
  const [historyRows, setHistoryRows] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [historyPage, setHistoryPage] = useState(1);

  const deviceNameMap = useMemo(() => {
    const map = {};
    devices.forEach((d) => {
      map[d.device_id] = d.device_name;
    });
    return map;
  }, [devices]);

  const loadData = useCallback(
    async ({ silent = false, silentError = false } = {}) => {
      if (inFlightEventsRef.current) return;
      inFlightEventsRef.current = true;
      if (!silent && !hasLoadedEventsRef.current) {
        setLoadingEvents(true);
      }
      try {
        const [devRes, evRes] = await Promise.all([
          listDevices(),
          listEvents({
            deviceId: deviceFilter || undefined,
            eventType: typeFilter || undefined,
            limit: 500,
            offset: 0,
          }),
        ]);
        const devList = devRes.devices || [];
        setDevices(devList);
        setEvents(evRes.events || []);
        hasLoadedEventsRef.current = true;
        setHistoryDeviceId((prev) =>
          prev || (devList.length > 0 ? String(devList[0].device_id) : "")
        );
        markRefreshed?.();
      } catch (err) {
        if (!silentError) {
          const parsed = err.parsedError || parseApiError(err);
          showError(getErrorTitle(parsed), parsed.message);
        }
      } finally {
        inFlightEventsRef.current = false;
        setLoadingEvents(false);
      }
    },
    [deviceFilter, typeFilter, markRefreshed]
  );

  const loadHistory = useCallback(
    async (devId, { silent = false, silentError = false } = {}) => {
      if (!devId) {
        setHistoryRows([]);
        return;
      }
      if (inFlightHistoryRef.current) return;
      inFlightHistoryRef.current = true;
      if (!silent && !hasLoadedHistoryRef.current) {
        setLoadingHistory(true);
      }
      try {
        const res = await getDeviceHistory(devId, { limit: 500, offset: 0 });
        setHistoryRows(res.history || []);
        hasLoadedHistoryRef.current = true;
      } catch (err) {
        if (!silentError) {
          const parsed = err.parsedError || parseApiError(err);
          showError(getErrorTitle(parsed), parsed.message);
        }
      } finally {
        inFlightHistoryRef.current = false;
        setLoadingHistory(false);
      }
    },
    []
  );

  useEffect(() => {
    loadData({ silent: isAutoRefreshTick, silentError: true });
  }, [loadData, refreshTrigger, isAutoRefreshTick]);

  useEffect(() => {
    if (historyDeviceId) {
      loadHistory(historyDeviceId, {
        silent: isAutoRefreshTick,
        silentError: isAutoRefreshTick,
      });
    }
  }, [historyDeviceId, loadHistory, refreshTrigger, isAutoRefreshTick]);

  // Reset pagination to page 1 when filters or sorting change
  useEffect(() => {
    setEventsPage(1);
  }, [search, deviceFilter, typeFilter, sortOrder]);

  useEffect(() => {
    setHistoryPage(1);
  }, [historyDeviceId]);

  const eventTypes = useMemo(() => {
    const types = new Set(events.map((e) => e.event_type).filter(Boolean));
    return Array.from(types).sort();
  }, [events]);

  const displayedEvents = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = events.filter((ev) => {
      if (!q) return true;
      return [ev.event_type, ev.message, deviceNameMap[ev.device_id]]
        .filter(Boolean)
        .some((val) => String(val).toLowerCase().includes(q));
    });
    return sortOrder === "asc" ? [...filtered].reverse() : filtered;
  }, [events, search, sortOrder, deviceNameMap]);

  const eventsTotalPages = Math.max(1, Math.ceil(displayedEvents.length / PAGE_SIZE));
  const safeEventsPage = Math.min(eventsPage, eventsTotalPages);
  const paginatedEvents = displayedEvents.slice(
    (safeEventsPage - 1) * PAGE_SIZE,
    safeEventsPage * PAGE_SIZE
  );

  const historyTotalPages = Math.max(1, Math.ceil(historyRows.length / PAGE_SIZE));
  const safeHistoryPage = Math.min(historyPage, historyTotalPages);
  const paginatedHistory = historyRows.slice(
    (safeHistoryPage - 1) * PAGE_SIZE,
    safeHistoryPage * PAGE_SIZE
  );

  const eventColumns = [
    {
      key: "created_at",
      label: "Timestamp",
      render: (row) => (
        <span className="small text-nowrap fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
          {formatTimestamp(row.created_at)}
        </span>
      ),
    },
    {
      key: "device_id",
      label: "Device",
      render: (row) => {
        if (!row.device_id) {
          return <span className="wlc-badge wlc-badge-neutral">Controller</span>;
        }
        return (
          <span className="fw-semibold text-nowrap" style={{ color: "var(--wlc-heading)" }}>
            {deviceNameMap[row.device_id] || `Device #${row.device_id}`}
          </span>
        );
      },
    },
    {
      key: "event_type",
      label: "Event Type",
      render: (row) => (
        <span className={`wlc-badge ${getEventBadgeClass(row.event_type)}`}>
          {row.event_type}
        </span>
      ),
    },
    {
      key: "message",
      label: "Description",
      cellClassName: "py-3",
      render: (row) => (
        <div
          style={{
            color: "var(--wlc-heading)",
            fontSize: "0.935rem",
            lineHeight: 1.55,
            minWidth: "260px",
            whiteSpace: "normal",
            wordBreak: "break-word",
          }}
        >
          {row.message}
        </div>
      ),
    },
  ];

  const historyColumns = [
    {
      key: "recorded_at",
      label: "Timestamp",
      render: (row) => (
        <span className="small text-nowrap fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
          {formatTimestamp(row.recorded_at)}
        </span>
      ),
    },
    {
      key: "previous_status",
      label: "Previous Status",
      render: (row) =>
        row.previous_status ? <StatusBadge status={row.previous_status} /> : <span>—</span>,
    },
    {
      key: "new_status",
      label: "New Status",
      render: (row) => <StatusBadge status={row.new_status} />,
    },
    {
      key: "reason",
      label: "Reason",
      cellClassName: "py-3",
      render: (row) => (
        <div
          style={{
            color: "var(--wlc-heading)",
            fontSize: "0.92rem",
            lineHeight: 1.5,
            minWidth: "240px",
            whiteSpace: "normal",
            wordBreak: "break-word",
          }}
        >
          {row.reason || "—"}
        </div>
      ),
    },
  ];

  return (
    <div className="d-flex flex-column gap-4">
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-2">
        <h2 className="h5 mb-0">Event Logs &amp; History</h2>
        <Button
          variant="outline-primary"
          size="sm"
          className="d-inline-flex align-items-center gap-1"
          onClick={() => {
            loadData();
            if (historyDeviceId) loadHistory(historyDeviceId);
          }}
        >
          <i className="bi bi-arrow-clockwise" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <Tab.Container activeKey={activeTab} onSelect={(k) => setActiveTab(k || "events")}>
        <div className="wlc-card">
          <div className="wlc-card-header pb-0 border-bottom-0">
            <Nav variant="tabs">
              <Nav.Item>
                <Nav.Link eventKey="events">Controller Event Logs</Nav.Link>
              </Nav.Item>
              <Nav.Item>
                <Nav.Link eventKey="history">Device Status History</Nav.Link>
              </Nav.Item>
            </Nav>
          </div>

          <Tab.Content>
            <Tab.Pane eventKey="events">
              <div className="p-3 border-top border-bottom">
                <Row className="g-2 align-items-center">
                  <Col xs={12} md={4}>
                    <InputGroup size="sm">
                      <InputGroup.Text>
                        <i className="bi bi-search" aria-hidden="true" />
                      </InputGroup.Text>
                      <Form.Control
                        placeholder="Search messages or event types..."
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                      />
                    </InputGroup>
                  </Col>
                  <Col xs={6} md={3}>
                    <Form.Select
                      size="sm"
                      value={deviceFilter}
                      onChange={(e) => setDeviceFilter(e.target.value)}
                      aria-label="Filter by device"
                    >
                      <option value="">All Devices</option>
                      {devices.map((d) => (
                        <option key={d.device_id} value={String(d.device_id)}>
                          {d.device_name} (#{d.device_id})
                        </option>
                      ))}
                    </Form.Select>
                  </Col>
                  <Col xs={6} md={3}>
                    <Form.Select
                      size="sm"
                      value={typeFilter}
                      onChange={(e) => setTypeFilter(e.target.value)}
                      aria-label="Filter by event type"
                    >
                      <option value="">All Event Types</option>
                      {eventTypes.map((et) => (
                        <option key={et} value={et}>
                          {et}
                        </option>
                      ))}
                    </Form.Select>
                  </Col>
                  <Col xs={12} md={2} className="text-md-end">
                    <Button
                      size="sm"
                      variant="light"
                      className="d-inline-flex align-items-center gap-1"
                      onClick={() => setSortOrder((prev) => (prev === "desc" ? "asc" : "desc"))}
                    >
                      <i className="bi bi-arrow-down-up" aria-hidden="true" />
                      {sortOrder === "desc" ? "Newest" : "Oldest"}
                    </Button>
                  </Col>
                </Row>
              </div>

              <DataTable
                columns={eventColumns}
                data={paginatedEvents}
                keyField="event_id"
                loading={loadingEvents && events.length === 0}
                emptyTitle="No Event Logs"
                emptyDescription="No audit events matched the selected filters."
              />

              <PaginationBar
                currentPage={safeEventsPage}
                totalItems={displayedEvents.length}
                pageSize={PAGE_SIZE}
                onPageChange={setEventsPage}
              />
            </Tab.Pane>

            <Tab.Pane eventKey="history">
              <div className="p-3 border-top border-bottom d-flex flex-wrap align-items-center justify-content-between gap-2">
                <div className="d-flex align-items-center gap-2">
                  <span className="small fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                    Device:
                  </span>
                  <Form.Select
                    size="sm"
                    value={historyDeviceId}
                    onChange={(e) => {
                      hasLoadedHistoryRef.current = false;
                      setHistoryDeviceId(e.target.value);
                    }}
                    style={{ minWidth: "240px" }}
                    aria-label="Select device for status history"
                  >
                    {devices.length === 0 && <option value="">No devices registered</option>}
                    {devices.map((d) => (
                      <option key={d.device_id} value={String(d.device_id)}>
                        {d.device_name} ({d.management_ip})
                      </option>
                    ))}
                  </Form.Select>
                </div>
                <span className="small fw-semibold" style={{ color: "var(--wlc-secondary-text)" }}>
                  {historyRows.length} transition{historyRows.length === 1 ? "" : "s"}
                </span>
              </div>

              <DataTable
                columns={historyColumns}
                data={paginatedHistory}
                keyField="history_id"
                loading={loadingHistory && historyRows.length === 0}
                emptyTitle="No Status History"
                emptyDescription="Select an Access Point to view its health transition history."
              />

              <PaginationBar
                currentPage={safeHistoryPage}
                totalItems={historyRows.length}
                pageSize={PAGE_SIZE}
                onPageChange={setHistoryPage}
              />
            </Tab.Pane>
          </Tab.Content>
        </div>
      </Tab.Container>
    </div>
  );
}
