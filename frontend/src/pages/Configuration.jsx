import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Col, Form, InputGroup, Row } from "react-bootstrap";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import EmptyState from "../components/EmptyState";
import LoadingSpinner from "../components/LoadingSpinner";
import StatusBadge from "../components/StatusBadge";
import { getConfiguration, updateConfiguration } from "../services/configService";
import { getDevice, listDevices } from "../services/deviceService";
import { getErrorTitle, parseApiError } from "../utils/errorHandler";
import { formatTimestamp } from "../utils/formatters";
import {
  closeLoading,
  showError,
  showLoading,
  showSuccess,
  showWarning,
} from "../utils/sweetAlert";

const MAC_REGEX = /^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$/;
const NAME_REGEX = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

export default function Configuration() {
  const { refreshTrigger, isAutoRefreshTick, triggerRefresh, markRefreshed } =
    useOutletContext();
  const [searchParams, setSearchParams] = useSearchParams();

  const [devices, setDevices] = useState([]);
  const [selectedId, setSelectedId] = useState(searchParams.get("deviceId") || "");
  const [deviceInfo, setDeviceInfo] = useState(null);
  const [configData, setConfigData] = useState(null);
  const [loadingDevices, setLoadingDevices] = useState(true);
  const [loadingConfig, setLoadingConfig] = useState(false);
  const [saving, setSaving] = useState(false);
  const [isDirty, setIsDirty] = useState(false);

  const inFlightListRef = useRef(false);
  const hasLoadedListRef = useRef(false);
  const inFlightConfigRef = useRef(false);
  const hasLoadedConfigRef = useRef(false);
  const isDirtyRef = useRef(false);

  const [form, setForm] = useState({
    device_name: "",
    mac_address: "",
    ssid: "",
    vlan_id: "",
    location: "",
    device_type: "",
  });

  const updateField = (field, value) => {
    setForm((prev) => ({ ...prev, [field]: value }));
    setIsDirty(true);
    isDirtyRef.current = true;
  };

  const loadDeviceList = useCallback(
    async ({ silent = false, silentError = false } = {}) => {
      if (inFlightListRef.current) return;
      inFlightListRef.current = true;
      if (!silent && !hasLoadedListRef.current) {
        setLoadingDevices(true);
      }
      try {
        const res = await listDevices();
        const list = res.devices || [];
        setDevices(list);
        hasLoadedListRef.current = true;
        if (list.length > 0) {
          const currentParam = searchParams.get("deviceId");
          const exists = list.some((d) => String(d.device_id) === String(currentParam));
          const nextId = exists ? String(currentParam) : String(list[0].device_id);
          setSelectedId(nextId);
        } else {
          setSelectedId("");
        }
        markRefreshed?.();
      } catch (err) {
        if (!silentError) {
          const parsed = err.parsedError || parseApiError(err);
          showError(getErrorTitle(parsed), parsed.message);
        }
      } finally {
        inFlightListRef.current = false;
        setLoadingDevices(false);
      }
    },
    [markRefreshed, searchParams]
  );

  const loadSelectedConfig = useCallback(
    async (deviceId, { silent = false, preserveDirty = false, silentError = false } = {}) => {
      if (!deviceId) {
        setDeviceInfo(null);
        setConfigData(null);
        return;
      }
      if (inFlightConfigRef.current) return;
      inFlightConfigRef.current = true;
      if (!silent && !hasLoadedConfigRef.current) {
        setLoadingConfig(true);
      }
      try {
        const [dev, cfg] = await Promise.all([
          getDevice(deviceId),
          getConfiguration(deviceId),
        ]);
        setDeviceInfo(dev);
        setConfigData(cfg);
        hasLoadedConfigRef.current = true;
        if (!preserveDirty) {
          setForm({
            device_name: cfg.device_name || "",
            mac_address: cfg.mac_address || "",
            ssid: cfg.ssid || "",
            vlan_id:
              cfg.vlan_id !== null && cfg.vlan_id !== undefined ? String(cfg.vlan_id) : "",
            location: cfg.location || "",
            device_type: cfg.device_type || "",
          });
          setIsDirty(false);
          isDirtyRef.current = false;
        }
      } catch (err) {
        if (!silentError) {
          const parsed = err.parsedError || parseApiError(err);
          showError(getErrorTitle(parsed), parsed.message);
        }
      } finally {
        inFlightConfigRef.current = false;
        setLoadingConfig(false);
      }
    },
    []
  );

  useEffect(() => {
    loadDeviceList({ silent: isAutoRefreshTick, silentError: isAutoRefreshTick });
  }, [loadDeviceList, refreshTrigger, isAutoRefreshTick]);

  useEffect(() => {
    if (selectedId) {
      loadSelectedConfig(selectedId, {
        silent: isAutoRefreshTick,
        preserveDirty: isAutoRefreshTick && isDirtyRef.current,
        silentError: isAutoRefreshTick,
      });
    }
  }, [selectedId, loadSelectedConfig, refreshTrigger, isAutoRefreshTick]);

  const handleSelectChange = (newId) => {
    hasLoadedConfigRef.current = false;
    setIsDirty(false);
    isDirtyRef.current = false;
    setSelectedId(newId);
    setSearchParams({ deviceId: newId });
  };

  const validateForm = () => {
    const trimmedName = form.device_name.trim();
    if (!NAME_REGEX.test(trimmedName)) {
      return "Device Name must be 1-64 characters using letters, digits, '.', '_', or '-'.";
    }
    const trimmedMac = form.mac_address.trim();
    if (trimmedMac && !MAC_REGEX.test(trimmedMac)) {
      return "MAC Address must match AA:BB:CC:DD:EE:FF format.";
    }
    if (form.ssid.trim().length > 32) {
      return "SSID must be at most 32 characters.";
    }
    if (form.vlan_id.trim() !== "") {
      const vlan = Number(form.vlan_id);
      if (!Number.isInteger(vlan) || vlan < 1 || vlan > 4094) {
        return "VLAN ID must be an integer between 1 and 4094.";
      }
    }
    if (form.location.trim().length > 128) {
      return "Location must be at most 128 characters.";
    }
    if (form.device_type.trim().length > 64) {
      return "Device Type must be at most 64 characters.";
    }
    return null;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!selectedId || saving) return;

    const validationError = validateForm();
    if (validationError) {
      showError("Invalid Configuration", validationError);
      return;
    }

    const payload = {
      device_name: form.device_name.trim(),
      mac_address: form.mac_address.trim() || null,
      ssid: form.ssid.trim() || null,
      vlan_id: form.vlan_id.trim() === "" ? null : Number(form.vlan_id),
      location: form.location.trim() || null,
      device_type: form.device_type.trim() || null,
    };

    setSaving(true);
    showLoading(
      "Applying Configuration...",
      "Saving desired configuration and pushing via gRPC ApplyConfiguration."
    );
    try {
      const updated = await updateConfiguration(selectedId, payload);
      closeLoading();
      setConfigData(updated);
      setIsDirty(false);
      isDirtyRef.current = false;
      await loadSelectedConfig(selectedId, { silent: true, preserveDirty: false });
      triggerRefresh();
      await showSuccess(
        "Configuration Synchronized",
        `AP '${updated.device_name}' acknowledged configuration v${updated.applied_version}.`
      );
    } catch (err) {
      closeLoading();
      const parsed = err.parsedError || parseApiError(err);
      await loadSelectedConfig(selectedId, {
        silent: true,
        preserveDirty: isDirtyRef.current,
      });
      triggerRefresh();

      if (
        parsed.code === "DEVICE_UNREACHABLE" ||
        parsed.code === "CONFIGURATION_DELIVERY_FAILED"
      ) {
        await showWarning(getErrorTitle(parsed), parsed.message);
      } else {
        await showError(getErrorTitle(parsed), parsed.message);
      }
    } finally {
      setSaving(false);
    }
  };

  if (loadingDevices && devices.length === 0) {
    return <LoadingSpinner label="Loading Access Points..." />;
  }

  if (!loadingDevices && devices.length === 0) {
    return (
      <div className="wlc-card">
        <EmptyState
          iconClass="bi-sliders"
          title="No Access Points Available"
          description="Onboard an Access Point before managing configuration."
          action={
            <Link to="/access-points" className="btn btn-primary btn-sm">
              Go to Access Points
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="d-flex flex-column gap-4">
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <h2 className="h5 mb-0">Device Configuration</h2>

        <div className="d-flex align-items-center gap-2">
          <Form.Select
            size="sm"
            value={selectedId}
            onChange={(e) => handleSelectChange(e.target.value)}
            style={{ minWidth: "240px" }}
            aria-label="Select Access Point"
          >
            {devices.map((dev) => (
              <option key={dev.device_id} value={String(dev.device_id)}>
                {dev.device_name} ({dev.management_ip})
              </option>
            ))}
          </Form.Select>
          <Button
            variant="outline-primary"
            size="sm"
            onClick={() => loadSelectedConfig(selectedId)}
            disabled={loadingConfig}
            aria-label="Reload configuration"
          >
            <i className="bi bi-arrow-clockwise" aria-hidden="true" />
          </Button>
        </div>
      </div>

      {loadingConfig && !configData ? (
        <div className="wlc-card">
          <LoadingSpinner label="Loading configuration and live device state..." />
        </div>
      ) : (
        configData && (
          <>
            {/* Synchronization Summary */}
            <div className="wlc-card p-3">
              <Row className="g-3 align-items-center">
                <Col xs={6} md={3}>
                  <div className="small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                    Sync Status
                  </div>
                  <div className="mt-1">
                    <StatusBadge status={configData.sync_status} />
                  </div>
                </Col>
                <Col xs={6} md={3}>
                  <div className="small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                    Desired Version
                  </div>
                  <div className="fw-bold fs-6 mt-1" style={{ color: "var(--wlc-heading)" }}>
                    v{configData.desired_version}
                  </div>
                </Col>
                <Col xs={6} md={3}>
                  <div className="small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                    Applied Version
                  </div>
                  <div className="fw-bold fs-6 mt-1" style={{ color: "var(--wlc-heading)" }}>
                    v{configData.applied_version}
                  </div>
                </Col>
                <Col xs={6} md={3}>
                  <div className="small fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                    Last Sync Time
                  </div>
                  <div className="small fw-semibold mt-1" style={{ color: "var(--wlc-heading)" }}>
                    {configData.last_synced_at
                      ? formatTimestamp(configData.last_synced_at)
                      : "Pending"}
                  </div>
                </Col>
              </Row>

              {configData.last_sync_error && (
                <Alert variant="warning" className="mt-3 mb-0 small py-2">
                  <i className="bi bi-exclamation-triangle-fill me-2" aria-hidden="true" />
                  <strong>Sync Error:</strong> {configData.last_sync_error}
                </Alert>
              )}

              {(configData.sync_status === "OUT_OF_SYNC" ||
                configData.sync_status === "DEVICE_UNREACHABLE") && (
                <Alert variant="info" className="mt-3 mb-0 small py-2">
                  <i className="bi bi-arrow-repeat me-2" aria-hidden="true" />
                  Desired configuration v{configData.desired_version} is queued for automatic
                  resynchronization on the next successful Echo check.
                </Alert>
              )}
            </div>

            <Row className="g-4">
              {/* Target Configuration Form */}
              <Col xs={12} lg={7}>
                <div className="wlc-card">
                  <div className="wlc-card-header d-flex justify-content-between align-items-center">
                    <h6 className="mb-0">Target Configuration</h6>
                    {isDirty && <span className="wlc-badge wlc-badge-warning">Unsaved changes</span>}
                  </div>

                  <Form className="p-4 d-flex flex-column gap-4" onSubmit={handleSubmit}>
                    <div className="wlc-subpanel p-3">
                      <div
                        className="small fw-bold text-uppercase mb-3"
                        style={{ color: "var(--wlc-heading)", letterSpacing: "0.05em" }}
                      >
                        Device Identity
                      </div>
                      <Row className="g-3">
                        <Col md={6}>
                          <Form.Label className="small fw-semibold">
                            Management IP (Immutable)
                          </Form.Label>
                          <InputGroup size="sm">
                            <InputGroup.Text>
                              <i className="bi bi-lock" aria-hidden="true" />
                            </InputGroup.Text>
                            <Form.Control
                              type="text"
                              value={deviceInfo?.management_ip || ""}
                              disabled
                              readOnly
                              className="font-mono"
                            />
                          </InputGroup>
                        </Col>

                        <Col md={6}>
                          <Form.Label className="small fw-semibold">
                            Device Name <span className="text-danger">*</span>
                          </Form.Label>
                          <Form.Control
                            size="sm"
                            type="text"
                            value={form.device_name}
                            onChange={(e) => updateField("device_name", e.target.value)}
                            required
                          />
                        </Col>

                        <Col md={6}>
                          <Form.Label className="small fw-semibold">MAC Address</Form.Label>
                          <Form.Control
                            size="sm"
                            type="text"
                            className="font-mono"
                            placeholder="AA:BB:CC:DD:EE:01"
                            value={form.mac_address}
                            onChange={(e) => updateField("mac_address", e.target.value)}
                          />
                        </Col>

                        <Col md={6}>
                          <Form.Label className="small fw-semibold">Device Type</Form.Label>
                          <Form.Control
                            size="sm"
                            type="text"
                            placeholder="e.g. WiFi6-AP"
                            value={form.device_type}
                            onChange={(e) => updateField("device_type", e.target.value)}
                          />
                        </Col>
                      </Row>
                    </div>

                    <div className="wlc-subpanel p-3">
                      <div
                        className="small fw-bold text-uppercase mb-3"
                        style={{ color: "var(--wlc-heading)", letterSpacing: "0.05em" }}
                      >
                        Wireless &amp; Location
                      </div>
                      <Row className="g-3">
                        <Col md={6}>
                          <Form.Label className="small fw-semibold">SSID</Form.Label>
                          <Form.Control
                            size="sm"
                            type="text"
                            maxLength={32}
                            placeholder="e.g. Campus-WLAN"
                            value={form.ssid}
                            onChange={(e) => updateField("ssid", e.target.value)}
                          />
                        </Col>

                        <Col md={6}>
                          <Form.Label className="small fw-semibold">VLAN ID (1–4094)</Form.Label>
                          <Form.Control
                            size="sm"
                            type="number"
                            min={1}
                            max={4094}
                            placeholder="e.g. 100"
                            value={form.vlan_id}
                            onChange={(e) => updateField("vlan_id", e.target.value)}
                          />
                        </Col>

                        <Col md={12}>
                          <Form.Label className="small fw-semibold">Location</Form.Label>
                          <Form.Control
                            size="sm"
                            type="text"
                            placeholder="e.g. Building-A Floor-1"
                            value={form.location}
                            onChange={(e) => updateField("location", e.target.value)}
                          />
                        </Col>
                      </Row>
                    </div>

                    <div className="d-flex justify-content-end pt-1">
                      <Button
                        variant="primary"
                        type="submit"
                        disabled={saving}
                        className="px-4 py-2 d-inline-flex align-items-center gap-2 fw-semibold"
                      >
                        <i className="bi bi-check2-circle" aria-hidden="true" />
                        {saving ? "Applying..." : "Apply Configuration"}
                      </Button>
                    </div>
                  </Form>
                </div>
              </Col>

              {/* Live Device State */}
              <Col xs={12} lg={5}>
                <div className="wlc-card h-100">
                  <div className="wlc-card-header d-flex justify-content-between align-items-center">
                    <h6 className="mb-0">Live Device State</h6>
                    <span
                      className={`wlc-badge ${
                        configData.live_reachable ? "wlc-badge-success" : "wlc-badge-danger"
                      }`}
                    >
                      {configData.live_reachable ? "Reachable" : "Offline"}
                    </span>
                  </div>
                  <div className="p-4 small">
                    {configData.live_reachable && configData.live_configuration ? (
                      <div className="d-flex flex-column gap-3">
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            Device Version
                          </span>
                          <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                            v{configData.live_config_version}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            Device Name
                          </span>
                          <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                            {configData.live_configuration.device_name}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            SSID
                          </span>
                          <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                            {configData.live_configuration.ssid || "—"}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            VLAN ID
                          </span>
                          <span className="fw-semibold" style={{ color: "var(--wlc-heading)" }}>
                            {configData.live_configuration.vlan_id ?? "—"}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            MAC Address
                          </span>
                          <span className="font-mono" style={{ color: "var(--wlc-heading)" }}>
                            {configData.live_configuration.mac_address || "—"}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            Device Type
                          </span>
                          <span style={{ color: "var(--wlc-heading)" }}>
                            {configData.live_configuration.device_type || "—"}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between border-bottom pb-2">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            Location
                          </span>
                          <span style={{ color: "var(--wlc-heading)" }}>
                            {configData.live_configuration.location || "—"}
                          </span>
                        </div>
                        <div className="d-flex justify-content-between">
                          <span className="fw-medium" style={{ color: "var(--wlc-secondary-text)" }}>
                            Updated At
                          </span>
                          <span style={{ color: "var(--wlc-heading)" }}>
                            {formatTimestamp(configData.live_updated_at)}
                          </span>
                        </div>
                      </div>
                    ) : (
                      <Alert variant="secondary" className="mb-0">
                        AP is unreachable via gRPC. Desired configuration v
                        {configData.desired_version} remains saved on the controller.
                      </Alert>
                    )}
                  </div>
                </div>
              </Col>
            </Row>
          </>
        )
      )}
    </div>
  );
}
