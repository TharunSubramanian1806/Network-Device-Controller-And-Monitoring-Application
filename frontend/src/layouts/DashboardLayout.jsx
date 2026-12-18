import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button } from "react-bootstrap";
import { Outlet, useLocation } from "react-router-dom";
import Sidebar from "../components/Sidebar";
import Topbar from "../components/Topbar";
import { API_BASE_URL } from "../services/api";
import { getControllerHealth } from "../services/monitoringService";

const AUTO_REFRESH_INTERVAL_MS = 12000;

const PAGE_TITLES = {
  "/": "Dashboard",
  "/access-points": "Access Points",
  "/configuration": "Configuration",
  "/events": "Event Logs",
};

export default function DashboardLayout() {
  const location = useLocation();
  const [showMobile, setShowMobile] = useState(false);
  const [backendConnected, setBackendConnected] = useState(true);
  const [backendChecking, setBackendChecking] = useState(true);
  const [healthInfo, setHealthInfo] = useState(null);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [refreshTrigger, setRefreshTrigger] = useState(0);
  const [isAutoRefreshTick, setIsAutoRefreshTick] = useState(false);
  const [autoRefreshEnabled, setAutoRefreshEnabled] = useState(true);

  const healthInFlightRef = useRef(false);

  const pageTitle = PAGE_TITLES[location.pathname] || "Page Not Found";

  const checkHealth = useCallback(async ({ silent = false } = {}) => {
    if (healthInFlightRef.current) return;
    healthInFlightRef.current = true;
    if (!silent) {
      setBackendChecking(true);
    }
    try {
      const data = await getControllerHealth();
      setHealthInfo(data);
      setBackendConnected(data?.status === "ok" || data?.database === "connected");
      setLastUpdated(new Date());
    } catch {
      setBackendConnected(false);
      setHealthInfo(null);
    } finally {
      healthInFlightRef.current = false;
      setBackendChecking(false);
    }
  }, []);

  useEffect(() => {
    checkHealth();
  }, [checkHealth, location.pathname]);

  const markRefreshed = useCallback(() => {
    setLastUpdated(new Date());
  }, []);

  const triggerRefresh = useCallback(() => {
    setIsAutoRefreshTick(false);
    checkHealth({ silent: false });
    setRefreshTrigger((prev) => prev + 1);
  }, [checkHealth]);

  useEffect(() => {
    if (!autoRefreshEnabled) return undefined;

    const timer = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      if (healthInFlightRef.current) return;
      setIsAutoRefreshTick(true);
      checkHealth({ silent: true });
      setRefreshTrigger((prev) => prev + 1);
    }, AUTO_REFRESH_INTERVAL_MS);

    return () => window.clearInterval(timer);
  }, [autoRefreshEnabled, checkHealth]);

  const outletContext = useMemo(
    () => ({
      refreshTrigger,
      isAutoRefreshTick,
      triggerRefresh,
      backendConnected,
      healthInfo,
      markRefreshed,
    }),
    [
      refreshTrigger,
      isAutoRefreshTick,
      triggerRefresh,
      backendConnected,
      healthInfo,
      markRefreshed,
    ]
  );

  return (
    <div className="wlc-shell">
      <Sidebar showMobile={showMobile} onCloseMobile={() => setShowMobile(false)} />

      <div className="wlc-main">
        <Topbar
          title={pageTitle}
          backendConnected={backendConnected}
          backendChecking={backendChecking}
          lastUpdated={lastUpdated}
          autoRefreshEnabled={autoRefreshEnabled}
          onToggleAutoRefresh={() => setAutoRefreshEnabled((prev) => !prev)}
          onToggleMobile={() => setShowMobile(true)}
          onRefresh={triggerRefresh}
          refreshing={backendChecking && !isAutoRefreshTick}
        />

        <main className="wlc-content">
          {!backendConnected && !backendChecking && (
            <Alert
              variant="danger"
              className="d-flex flex-wrap align-items-center justify-content-between gap-2 rounded-3 mb-4"
            >
              <div className="d-flex align-items-center gap-2">
                <i className="bi bi-exclamation-triangle-fill" aria-hidden="true" />
                <span>
                  <strong>Controller unreachable</strong> at{" "}
                  <code className="font-mono">{API_BASE_URL}</code>
                </span>
              </div>
              <Button
                variant="outline-danger"
                size="sm"
                onClick={triggerRefresh}
                className="d-inline-flex align-items-center gap-1"
              >
                <i className="bi bi-arrow-clockwise" aria-hidden="true" />
                Retry
              </Button>
            </Alert>
          )}

          <Outlet context={outletContext} />
        </main>
      </div>
    </div>
  );
}
