import { NavLink } from "react-router-dom";
import { Offcanvas } from "react-bootstrap";

const NAV_SECTIONS = [
  {
    title: "OVERVIEW",
    items: [{ to: "/", label: "Dashboard", iconClass: "bi-speedometer2", end: true }],
  },
  {
    title: "MANAGEMENT",
    items: [
      { to: "/access-points", label: "Access Points", iconClass: "bi-router" },
      { to: "/configuration", label: "Configuration", iconClass: "bi-sliders" },
      { to: "/events", label: "Event Logs", iconClass: "bi-journal-text" },
    ],
  },
];

function SidebarContent({ onNavigate }) {
  return (
    <div className="d-flex flex-column h-100">
      <div className="wlc-brand d-flex align-items-center gap-3">
        <div className="wlc-brand-icon">
          <i className="bi bi-broadcast-pin" aria-hidden="true" />
        </div>
        <div>
          <div
            className="fw-bold"
            style={{
              color: "var(--wlc-heading)",
              letterSpacing: "-0.015em",
              fontSize: "1.1rem",
              lineHeight: 1.2,
            }}
          >
            embedWLC
          </div>
          <div
            style={{
              color: "var(--wlc-secondary-text)",
              fontSize: "0.78rem",
              fontWeight: 500,
            }}
          >
            Wireless Network Controller
          </div>
        </div>
      </div>

      <nav className="flex-grow-1 py-2 overflow-auto" aria-label="Primary navigation">
        {NAV_SECTIONS.map((section) => (
          <div key={section.title}>
            <div className="wlc-nav-section">{section.title}</div>
            {section.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={onNavigate}
                className={({ isActive }) => `wlc-nav-link ${isActive ? "active" : ""}`}
              >
                <i className={`bi ${item.iconClass}`} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
    </div>
  );
}

export default function Sidebar({ showMobile, onCloseMobile }) {
  return (
    <>
      <aside className="wlc-sidebar d-none d-lg-flex">
        <SidebarContent />
      </aside>

      <Offcanvas
        show={showMobile}
        onHide={onCloseMobile}
        placement="start"
        className="d-lg-none wlc-sidebar-offcanvas"
      >
        <Offcanvas.Header closeButton className="border-bottom py-2 px-3">
          <Offcanvas.Title className="fs-6 fw-bold" style={{ color: "var(--wlc-heading)" }}>
            embedWLC
          </Offcanvas.Title>
        </Offcanvas.Header>
        <Offcanvas.Body className="p-0">
          <SidebarContent onNavigate={onCloseMobile} />
        </Offcanvas.Body>
      </Offcanvas>
    </>
  );
}
