import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Col, Form, InputGroup, Modal, Row, Spinner } from "react-bootstrap";
import { useNavigate, useOutletContext } from "react-router-dom";
import DataTable from "../components/DataTable";
import PaginationBar from "../components/PaginationBar";
import StatusBadge from "../components/StatusBadge";
import {
  deleteDevice,
  getDevice,
  listDevices,
  onboardDevice,
  updateDevice,
} from "../services/deviceService";
import { checkDeviceHealth } from "../services/monitoringService";
import { getErrorTitle, parseApiError } from "../utils/errorHandler";
import { formatTimestamp } from "../utils/formatters";
import {
  closeLoading,
  showConfirmation,
  showError,
  showLoading,
  showSuccess,
  showWarning,
} from "../utils/sweetAlert";

const PAGE_SIZE = 10;
const MAC_REGEX = /^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$/;
const NAME_REGEX = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

export default function AccessPoints() {
  const navigate = useNavigate();
  const { refreshTrigger, isAutoRefreshTick, triggerRefresh, markRefreshed } =
    useOutletContext();

  const [devices, setDevices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [checkingDeviceIds, setCheckingDeviceIds] = useState({});
  const inFlightRef = useRef(false);
  const hasLoadedRef = useRef(false);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [typeFilter, setTypeFilter] = useState("ALL");
  const [page, setPage] = useState(1);

  // Add AP Modal State
  const [showAddModal, setShowAddModal] = useState(false);
  const [managementIp, setManagementIp] = useState("");
  const [grpcPort, setGrpcPort] = useState("50051");
  const [submitting, setSubmitting] = useState(false);

  // View Details Modal State
  const [selectedDevice, setSelectedDevice] = useState(null);

  // Edit AP Modal State
  const [editTarget, setEditTarget] = useState(null);
  const [editForm, setEditForm] = useState({
    device_name: "",
    mac_address: "",
    device_type: "",
    location: "",
  });
  const [savingEdit, setSavingEdit] = useState(false);

  const loadDevices = useCallback(
    async ({ silent = false, silentError = false } = {}) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      if (!silent && !hasLoadedRef.current) {
        setLoading(true);
      }
      try {
        const res = await listDevices();
        setDevices(res.devices || []);
        hasLoadedRef.current = true;
        markRefreshed?.();
      } catch (err) {
        if (!silentError) {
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
    loadDevices({ silent: isAutoRefreshTick, silentError: true });
  }, [loadDevices, refreshTrigger, isAutoRefreshTick]);

  const deviceTypes = useMemo(() => {
    const unique = new Set(devices.map((d) => d.device_type).filter(Boolean));
    return Array.from(unique).sort();
  }, [devices]);

  const filteredDevices = useMemo(() => {
    const q = search.trim().toLowerCase();
    return devices.filter((dev) => {
      if (statusFilter !== "ALL" && dev.status !== statusFilter) return false;
      if (typeFilter !== "ALL" && dev.device_type !== typeFilter) return false;
      if (!q) return true;
      return [
        dev.device_name,
        dev.device_uid,
        dev.management_ip,
        dev.mac_address,
        dev.location,
        String(dev.device_id),
      ]
        .filter(Boolean)
        .some((val) => String(val).toLowerCase().includes(q));
    });
  }, [devices, search, statusFilter, typeFilter]);

  const totalPages = Math.max(1, Math.ceil(filteredDevices.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const paginatedDevices = filteredDevices.slice(
    (safePage - 1) * PAGE_SIZE,
    safePage * PAGE_SIZE
  );

  useEffect(() => {
    setPage(1);
  }, [search, statusFilter, typeFilter]);

  const handleOnboardSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;

    const cleanIp = managementIp.trim();
    if (!cleanIp) {
      showError("Validation Error", "Please enter a valid management IP address.");
      return;
    }
    const parsedPort = Number(grpcPort);
    if (
      grpcPort.trim() !== "" &&
      (!Number.isInteger(parsedPort) || parsedPort < 1 || parsedPort > 65535)
    ) {
      showError("Validation Error", "gRPC port must be an integer between 1 and 65535.");
      return;
    }

    setSubmitting(true);
    showLoading(
      "Onboarding Access Point...",
      `Connecting to ${cleanIp}:${grpcPort || 50051} via gRPC GetDeviceInfo.`
    );
    try {
      const created = await onboardDevice({
        management_ip: cleanIp,
        grpc_port: grpcPort.trim() ? parsedPort : undefined,
      });
      closeLoading();
      setShowAddModal(false);
      setManagementIp("");
      setGrpcPort("50051");
      await loadDevices({ silentError: true });
      triggerRefresh();
      await showSuccess(
        "Access Point Onboarded",
        `Registered '${created.device_name}' (${created.device_uid}) with Management IP ${created.management_ip}.`
      );
    } catch (err) {
      closeLoading();
      const parsed = err.parsedError || parseApiError(err);
      showError(getErrorTitle(parsed), parsed.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleViewDetails = async (deviceId) => {
    showLoading("Loading Details...", "Fetching Access Point information.");
    try {
      const data = await getDevice(deviceId);
      closeLoading();
      setSelectedDevice(data);
    } catch (err) {
      closeLoading();
      const parsed = err.parsedError || parseApiError(err);
      showError(getErrorTitle(parsed), parsed.message);
    }
  };

  const handleOpenEdit = (row) => {
    setEditTarget(row);
    setEditForm({
      device_name: row.device_name || "",
      mac_address: row.mac_address || "",
      device_type: row.device_type || "",
      location: row.location || "",
    });
  };

  const handleEditSubmit = async (e) => {
    e.preventDefault();
    if (!editTarget || savingEdit) return;

    const trimmedName = editForm.device_name.trim();
    if (!NAME_REGEX.test(trimmedName)) {
      showError(
        "Invalid Device Name",
        "Device Name must be 1-64 characters using letters, digits, '.', '_', or '-'."
      );
      return;
    }
    const trimmedMac = editForm.mac_address.trim();
    if (trimmedMac && !MAC_REGEX.test(trimmedMac)) {
      showError("Invalid MAC Address", "MAC Address must match AA:BB:CC:DD:EE:FF format.");
      return;
    }
    if (editForm.device_type.trim().length > 64) {
      showError("Invalid Device Type", "Device Type must be at most 64 characters.");
      return;
    }
    if (editForm.location.trim().length > 128) {
      showError("Invalid Location", "Location must be at most 128 characters.");
      return;
    }

    setSavingEdit(true);
    showLoading("Updating Access Point...", `Saving metadata for '${editTarget.device_name}'.`);
    try {
      const updated = await updateDevice(editTarget.device_id, {
        device_name: trimmedName,
        mac_address: trimmedMac || null,
        device_type: editForm.device_type.trim() || null,
        location: editForm.location.trim() || null,
      });
      closeLoading();
      setEditTarget(null);
      await loadDevices({ silentError: true });
      triggerRefresh();
      await showSuccess(
        "Access Point Updated",
        `Updated metadata for '${updated.device_name}'.`
      );
    } catch (err) {
      closeLoading();
      const parsed = err.parsedError || parseApiError(err);
      showError(getErrorTitle(parsed), parsed.message);
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (row) => {
    const confirmed = await showConfirmation({
      title: `Delete '${row.device_name}'?`,
      text: `Remove ${row.device_name} (${row.management_ip}) from the controller registry?`,
      confirmButtonText: "Delete",
      isDanger: true,
    });
    if (!confirmed) return;

    showLoading("Deleting Access Point...", `Removing '${row.device_name}' from controller.`);
    try {
      await deleteDevice(row.device_id);
      closeLoading();
      await loadDevices({ silentError: true });
      triggerRefresh();
      await showSuccess("Device Deleted", `'${row.device_name}' has been removed.`);
    } catch (err) {
      closeLoading();
      const parsed = err.parsedError || parseApiError(err);
      showError(getErrorTitle(parsed), parsed.message);
    }
  };

  const handleCheckHealth = async (row) => {
    const devId = row.device_id;
    if (checkingDeviceIds[devId]) return;

    setCheckingDeviceIds((prev) => ({ ...prev, [devId]: true }));
    try {
      const result = await checkDeviceHealth(devId);
      setDevices((prev) =>
        prev.map((item) =>
          item.device_id === devId
            ? {
                ...item,
                status: result.status,
                consecutive_failures: result.consecutive_failures,
                last_heartbeat: result.last_heartbeat,
              }
            : item
        )
      );
      setSelectedDevice((prev) =>
        prev && prev.device_id === devId
          ? {
              ...prev,
              status: result.status,
              consecutive_failures: result.consecutive_failures,
              last_heartbeat: result.last_heartbeat,
            }
          : prev
      );
      await loadDevices({ silent: true, silentError: true });
      triggerRefresh();

      if (result.status === "ONLINE" && result.consecutive_failures === 0) {
        await showSuccess(
          "Access Point Online",
          `'${row.device_name}' (${row.management_ip}) responded to Echo and is ONLINE.`
        );
      } else if (result.status === "OFFLINE") {
        await showError(
          "Access Point Offline",
          `'${row.device_name}' (${row.management_ip}) failed the Echo check (${result.consecutive_failures} consecutive failures) and is OFFLINE.`
        );
      } else {
        await showWarning(
          "Echo Check Failed",
          `'${row.device_name}' (${row.management_ip}) did not respond (${result.consecutive_failures} consecutive failure). Status remains ${result.status} until the offline threshold is reached.`
        );
      }
    } catch (err) {
      const parsed = err.parsedError || parseApiError(err);
      showError(getErrorTitle(parsed), parsed.message);
    } finally {
      setCheckingDeviceIds((prev) => ({ ...prev, [devId]: false }));
    }
  };

  const columns = [
    {
      key: "device_uid",
      label: "Device ID",
      render: (row) => (
        <div>
          <span className="font-mono fw-semibold" style={{ color: "var(--wlc-heading)" }}>
            {row.device_uid || "—"}
          </span>
          <span className="ms-1 small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
            (#{row.device_id})
          </span>
        </div>
      ),
    },
    {
      key: "device_name",
      label: "Device Name",
      render: (row) => (
        <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
          {row.device_name}
        </span>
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
      key: "mac_address",
      label: "MAC Address",
      render: (row) => (
        <span className="font-mono small" style={{ color: "var(--wlc-body)" }}>
          {row.mac_address || "—"}
        </span>
      ),
    },
    { key: "device_type", label: "Device Type" },
    { key: "location", label: "Location" },
    {
      key: "status",
      label: "Health Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "actions",
      label: "Actions",
      render: (row) => {
        const isChecking = Boolean(checkingDeviceIds[row.device_id]);
        return (
          <div className="d-flex flex-wrap gap-1">
            <Button
              variant="light"
              size="sm"
              className="border"
              title="Check Health (Echo)"
              aria-label={`Check health for ${row.device_name}`}
              disabled={isChecking}
              onClick={() => handleCheckHealth(row)}
            >
              {isChecking ? (
                <Spinner
                  as="span"
                  animation="border"
                  size="sm"
                  role="status"
                  aria-hidden="true"
                  style={{ color: "var(--wlc-primary)" }}
                />
              ) : (
                <i
                  className="bi bi-arrow-clockwise"
                  style={{ color: "var(--wlc-primary)" }}
                  aria-hidden="true"
                />
              )}
            </Button>
            <Button
              variant="light"
              size="sm"
              className="border"
              title="View Details"
              aria-label={`View ${row.device_name}`}
              onClick={() => handleViewDetails(row.device_id)}
            >
              <i className="bi bi-eye" aria-hidden="true" />
            </Button>
            <Button
              variant="light"
              size="sm"
              className="border"
              title="Edit Access Point"
              aria-label={`Edit ${row.device_name}`}
              onClick={() => handleOpenEdit(row)}
            >
              <i className="bi bi-pencil-square" style={{ color: "var(--wlc-primary)" }} aria-hidden="true" />
            </Button>
            <Button
              variant="light"
              size="sm"
              className="border"
              title="Delete Access Point"
              aria-label={`Delete ${row.device_name}`}
              onClick={() => handleDelete(row)}
            >
              <i className="bi bi-trash" style={{ color: "var(--wlc-offline)" }} aria-hidden="true" />
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="d-flex flex-column gap-4">
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-2">
        <div className="d-flex align-items-center gap-2">
          <h2 className="h5 mb-0">Access Points</h2>
          <span className="wlc-badge wlc-badge-info">{devices.length} Total</span>
        </div>
        <div className="d-flex gap-2">
          <Button
            variant="outline-primary"
            size="sm"
            onClick={() => loadDevices()}
            disabled={loading}
            className="d-inline-flex align-items-center gap-1"
          >
            <i className="bi bi-arrow-clockwise" aria-hidden="true" />
            Refresh
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => setShowAddModal(true)}
            className="d-inline-flex align-items-center gap-1"
          >
            <i className="bi bi-plus-lg" aria-hidden="true" />
            Add Access Point
          </Button>
        </div>
      </div>

      {/* Filters */}
      <div className="wlc-card p-3">
        <Row className="g-2 align-items-center">
          <Col xs={12} md={5}>
            <InputGroup size="sm">
              <InputGroup.Text>
                <i className="bi bi-search" aria-hidden="true" />
              </InputGroup.Text>
              <Form.Control
                placeholder="Search by name, ID, IP, MAC, or location..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </InputGroup>
          </Col>
          <Col xs={6} md={3}>
            <Form.Select
              size="sm"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by health status"
            >
              <option value="ALL">All Health Statuses</option>
              <option value="ONLINE">ONLINE</option>
              <option value="OFFLINE">OFFLINE</option>
              <option value="UNKNOWN">UNKNOWN</option>
            </Form.Select>
          </Col>
          <Col xs={6} md={3}>
            <Form.Select
              size="sm"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              aria-label="Filter by device type"
            >
              <option value="ALL">All Device Types</option>
              {deviceTypes.map((dtype) => (
                <option key={dtype} value={dtype}>
                  {dtype}
                </option>
              ))}
            </Form.Select>
          </Col>
          <Col
            xs={12}
            md={1}
            className="text-md-end small fw-semibold"
            style={{ color: "var(--wlc-secondary-text)" }}
          >
            {filteredDevices.length} AP{filteredDevices.length === 1 ? "" : "s"}
          </Col>
        </Row>
      </div>

      {/* Table */}
      <div className="wlc-card">
        <DataTable
          columns={columns}
          data={paginatedDevices}
          keyField="device_id"
          loading={loading && devices.length === 0}
          emptyTitle="No Matching Access Points"
          emptyDescription="Adjust filters or add an Access Point using its management IP."
          emptyAction={
            <Button size="sm" variant="primary" onClick={() => setShowAddModal(true)}>
              <i className="bi bi-plus-lg me-1" aria-hidden="true" />
              Add Access Point
            </Button>
          }
        />

        <PaginationBar
          currentPage={safePage}
          totalItems={filteredDevices.length}
          pageSize={PAGE_SIZE}
          onPageChange={setPage}
        />
      </div>

      {/* Add Access Point Modal */}
      <Modal show={showAddModal} onHide={() => !submitting && setShowAddModal(false)} centered>
        <Form onSubmit={handleOnboardSubmit}>
          <Modal.Header closeButton={!submitting}>
            <Modal.Title className="h6 fw-bold">Add Access Point</Modal.Title>
          </Modal.Header>
          <Modal.Body className="d-flex flex-column gap-3">
            <Form.Group controlId="addManagementIp">
              <Form.Label className="small fw-semibold">
                Management IP Address <span className="text-danger">*</span>
              </Form.Label>
              <Form.Control
                type="text"
                placeholder="e.g. 172.28.0.11"
                value={managementIp}
                onChange={(e) => setManagementIp(e.target.value)}
                required
                autoFocus
              />
              <Form.Text style={{ color: "var(--wlc-secondary-text)" }}>
                AP network range: 172.28.0.11 – 172.28.0.15
              </Form.Text>
            </Form.Group>
            <Form.Group controlId="addGrpcPort">
              <Form.Label className="small fw-semibold">gRPC Port</Form.Label>
              <Form.Control
                type="number"
                min={1}
                max={65535}
                value={grpcPort}
                onChange={(e) => setGrpcPort(e.target.value)}
              />
            </Form.Group>
          </Modal.Body>
          <Modal.Footer>
            <Button variant="light" onClick={() => setShowAddModal(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button variant="primary" type="submit" disabled={submitting}>
              {submitting ? "Onboarding..." : "Onboard Access Point"}
            </Button>
          </Modal.Footer>
        </Form>
      </Modal>

      {/* Edit Access Point Modal */}
      <Modal show={Boolean(editTarget)} onHide={() => !savingEdit && setEditTarget(null)} centered>
        <Form onSubmit={handleEditSubmit}>
          <Modal.Header closeButton={!savingEdit}>
            <Modal.Title className="h6 fw-bold">
              Edit Access Point — {editTarget?.device_name}
            </Modal.Title>
          </Modal.Header>
          <Modal.Body className="d-flex flex-column gap-3">
            <Form.Group controlId="editManagementIp">
              <Form.Label className="small fw-semibold">Management IP (Immutable)</Form.Label>
              <InputGroup size="sm">
                <InputGroup.Text>
                  <i className="bi bi-lock" aria-hidden="true" />
                </InputGroup.Text>
                <Form.Control
                  type="text"
                  value={editTarget ? `${editTarget.management_ip}:${editTarget.grpc_port}` : ""}
                  disabled
                  readOnly
                  className="font-mono"
                />
              </InputGroup>
            </Form.Group>

            <Form.Group controlId="editDeviceName">
              <Form.Label className="small fw-semibold">
                Device Name <span className="text-danger">*</span>
              </Form.Label>
              <Form.Control
                size="sm"
                type="text"
                value={editForm.device_name}
                onChange={(e) =>
                  setEditForm((prev) => ({ ...prev, device_name: e.target.value }))
                }
                required
              />
            </Form.Group>

            <Form.Group controlId="editMacAddress">
              <Form.Label className="small fw-semibold">MAC Address</Form.Label>
              <Form.Control
                size="sm"
                type="text"
                className="font-mono"
                placeholder="AA:BB:CC:DD:EE:01"
                value={editForm.mac_address}
                onChange={(e) =>
                  setEditForm((prev) => ({ ...prev, mac_address: e.target.value }))
                }
              />
            </Form.Group>

            <Row className="g-3">
              <Col sm={6}>
                <Form.Group controlId="editDeviceType">
                  <Form.Label className="small fw-semibold">Device Type</Form.Label>
                  <Form.Control
                    size="sm"
                    type="text"
                    value={editForm.device_type}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, device_type: e.target.value }))
                    }
                  />
                </Form.Group>
              </Col>
              <Col sm={6}>
                <Form.Group controlId="editLocation">
                  <Form.Label className="small fw-semibold">Location</Form.Label>
                  <Form.Control
                    size="sm"
                    type="text"
                    value={editForm.location}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, location: e.target.value }))
                    }
                  />
                </Form.Group>
              </Col>
            </Row>
          </Modal.Body>
          <Modal.Footer>
            <Button variant="light" onClick={() => setEditTarget(null)} disabled={savingEdit}>
              Cancel
            </Button>
            <Button variant="primary" type="submit" disabled={savingEdit}>
              {savingEdit ? "Saving..." : "Save Changes"}
            </Button>
          </Modal.Footer>
        </Form>
      </Modal>

      {/* View Details Modal */}
      <Modal
        show={Boolean(selectedDevice)}
        onHide={() => setSelectedDevice(null)}
        centered
        size="lg"
      >
        <Modal.Header closeButton>
          <Modal.Title className="h6 fw-bold">
            Access Point Details — {selectedDevice?.device_name}
          </Modal.Title>
        </Modal.Header>
        <Modal.Body>
          {selectedDevice && (
            <Row className="g-3 small">
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Controller ID
                </div>
                <div className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                  #{selectedDevice.device_id}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  DEVICE_ID
                </div>
                <div className="font-mono fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                  {selectedDevice.device_uid || "—"}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Management IP (Immutable)
                </div>
                <div className="font-mono fw-medium" style={{ color: "var(--wlc-heading)" }}>
                  {selectedDevice.management_ip}:{selectedDevice.grpc_port}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  MAC Address
                </div>
                <div className="font-mono" style={{ color: "var(--wlc-heading)" }}>
                  {selectedDevice.mac_address || "—"}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Device Type
                </div>
                <div style={{ color: "var(--wlc-heading)" }}>
                  {selectedDevice.device_type || "—"}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Location
                </div>
                <div style={{ color: "var(--wlc-heading)" }}>
                  {selectedDevice.location || "—"}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Health Status
                </div>
                <div className="mt-1">
                  <StatusBadge status={selectedDevice.status} />
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Consecutive Failures
                </div>
                <div className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                  {selectedDevice.consecutive_failures}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Config Sync Status
                </div>
                <div className="mt-1">
                  <StatusBadge status={selectedDevice.sync_status} />
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Versions (Desired / Applied)
                </div>
                <div className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                  v{selectedDevice.desired_version} / v{selectedDevice.applied_version}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Last Successful Echo
                </div>
                <div style={{ color: "var(--wlc-heading)" }}>
                  {formatTimestamp(selectedDevice.last_heartbeat)}
                </div>
              </Col>
              <Col sm={6}>
                <div className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                  Registered At
                </div>
                <div style={{ color: "var(--wlc-heading)" }}>
                  {formatTimestamp(selectedDevice.created_at)}
                </div>
              </Col>
            </Row>
          )}
        </Modal.Body>
        <Modal.Footer>
          <Button variant="light" onClick={() => setSelectedDevice(null)}>
            Close
          </Button>
          {selectedDevice && (
            <Button
              variant="primary"
              onClick={() => {
                const id = selectedDevice.device_id;
                setSelectedDevice(null);
                navigate(`/configuration?deviceId=${id}`);
              }}
            >
              Configure AP
            </Button>
          )}
        </Modal.Footer>
      </Modal>
    </div>
  );
}
