# Network Device Controller and Monitoring Application

The **Network Device Controller and Monitoring Application** is a simulated Wireless LAN Controller (WLC) platform built with **Python**, **FastAPI**, **gRPC**, **Protocol Buffers**, **SQLite**, **React**, **Bootstrap**, and **Docker Compose**. It models how a centralized enterprise network controller discovers, monitors, configures, and tracks multiple Access Points (APs) across an isolated container network.

Each simulated AP runs in its own Docker container with an independent gRPC server and its own persistent SQLite database. The central controller exposes a REST API for the React web dashboard, stores centralized state in its own SQLite database, pushes configuration updates to APs via gRPC, and runs a background health monitor that detects offline APs and automatically resynchronizes pending configurations when an AP recovers.

---

## 🎥 Project Demo

Watch the application walkthrough:

[▶ Demo Video](https://www.image2url.com/r2/default/videos/1798020666878-1b183a4f-c9fc-4984-b78a-8e639947907d.mp4)

---

## Key Features

### Implemented Functionality

- **Centralized AP Management:** Onboard, list, inspect, update metadata, and remove simulated APs through REST APIs and the web UI.
- **AP Onboarding via gRPC (`GetDeviceInfo`):** When given an AP's management IP and gRPC port, the controller queries the AP over gRPC to retrieve its device ID, name, MAC address, device type, location, and current configuration version before registering it.
- **Duplicate Protection & Immutable Management IP:** Enforces unique `device_uid`, `device_name`, and `management_ip` (HTTP `409 Conflict` on duplicates) and prevents `management_ip` changes after onboarding.
- **Configuration Management & Synchronization:** Stores desired configuration (`device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`) in the controller database, increments `desired_version`, pushes changes via gRPC (`ApplyConfiguration`), and tracks persistent sync states (`SYNCED`, `OUT_OF_SYNC`, `DEVICE_UNREACHABLE`).
- **Periodic gRPC Echo Health Monitoring:** Background `AsyncHealthMonitor` polls every registered AP at a configurable interval (default `60s`), marks APs `OFFLINE` after consecutive failures (default `2`), and records transitions back to `ONLINE`.
- **Automatic Pending Configuration Recovery:** If a configuration change is saved while an AP is offline or unreachable, the controller automatically retries delivery when the AP responds to a subsequent `Echo` health check.
- **Device Status History & Audit Event Logs:** Records timestamped `ONLINE`/`OFFLINE`/`UNKNOWN` status transitions (`device_status_history`) and controller/device audit events (`event_logs`).
- **Enterprise Web Dashboard:** Light beige React + Bootstrap 5.3 administration dashboard served by Nginx with reverse-proxied same-origin API routing.
- **Persistent Multi-Container Deployment:** Runs 7 containers (`frontend`, `controller`, and `ap-1` through `ap-5`) on a custom Docker bridge network with static AP IPs and Docker named volumes.

### Not Part of Current Scope (Potential Future Work)

- Physical hardware AP integration (APs are currently simulated Python gRPC containers).
- User authentication, authorization, and role-based access control (RBAC).
- Active RF radio tuning (`channel`, `tx_power_dbm`, `channel_width_mhz` columns exist in schema/settings placeholders, but the active config API and protobuf payload currently manage identity, SSID, and VLAN).
- Production TLS/HTTPS termination and external reverse proxy setup.

---

## Technology Stack

| Component | Technology |
|---|---|
| **Controller Backend** | Python 3.12, FastAPI, Pydantic |
| **ASGI Web Server** | Uvicorn |
| **Frontend UI** | React 18, Vite 5, Bootstrap 5.3, React-Bootstrap, Bootstrap Icons, Recharts, SweetAlert2, Axios |
| **Device Communication** | gRPC (`grpcio`, `grpcio-tools`), Protocol Buffers (`proto3`) |
| **Simulated AP Agent** | Python 3.12 gRPC server (`devices/`) |
| **Database** | SQLite 3 (controller DB + per-AP DBs) |
| **Frontend Web Server / Proxy** | Nginx (`nginx:1.27-alpine`) |
| **Containerization & Orchestration** | Docker, Docker Compose |
| **Testing** | `pytest`, `httpx` |

---

## System Architecture

### Communication Flow

1. A user opens the **Network Device Controller and Monitoring Application** dashboard in a browser (`http://localhost:3000`).
2. **Nginx** (`wlc-frontend`) serves the compiled React SPA static files (`dist/`).
3. Browser API calls use relative `/api/...` and `/health` paths, keeping all browser requests **same-origin** (no CORS middleware is required on the controller).
4. **Nginx** forwards `/api/` and `/health` requests over the Docker network (`wlc_net`) to the **FastAPI Controller** (`http://controller:8000`).
5. **FastAPI** validates requests with Pydantic, delegates to controller services (`device_service`, `config_service`, `status_service`, `event_service`), and reads/writes the controller's central SQLite database (`/data/wireless_controller.db`).
6. For AP discovery, configuration retrieval/updates, and health checks, the controller acts as a **gRPC client** and connects directly to each AP's gRPC server (`<management_ip>:50051`).
7. Each simulated **AP container** (`ap-1`..`ap-5`) runs a gRPC server (`DeviceService`) and persists its own identity and applied configuration in its own isolated SQLite database (`/data/device.db`).
8. The controller's background **`AsyncHealthMonitor`** periodically sends gRPC `Echo` checks to every registered AP, updates availability status/history, and automatically resyncs any `OUT_OF_SYNC` or `DEVICE_UNREACHABLE` configuration when an AP becomes reachable again.

> **Important:** The browser communicates **only** with Nginx / FastAPI over HTTP REST. It never communicates directly with AP containers or via gRPC.

### Architecture Diagram

```mermaid
flowchart LR
    User["Browser (React UI)"] -->|HTTP :3000\nSPA + /api + /health| Nginx["wlc-frontend\n(Nginx :80)"]
    Nginx -->|HTTP REST\nhttp://controller:8000| Controller["wlc-controller\n(FastAPI + Uvicorn + AsyncHealthMonitor)"]
    Controller <-->|SQLite| CtrlDB[("Controller SQLite DB\n(controller_data volume)")]

    Controller -->|gRPC :50051\nGetDeviceInfo / ApplyConfiguration\nGetConfiguration / Echo| AP1["wlc-ap-1 (172.28.0.11)"]
    Controller -->|gRPC :50051| AP2["wlc-ap-2 (172.28.0.12)"]
    Controller -->|gRPC :50051| AP3["wlc-ap-3 (172.28.0.13)"]
    Controller -->|gRPC :50051| AP4["wlc-ap-4 (172.28.0.14)"]
    Controller -->|gRPC :50051| AP5["wlc-ap-5 (172.28.0.15)"]

    AP1 <--> DB1[("ap1_data\ndevice.db")]
    AP2 <--> DB2[("ap2_data\ndevice.db")]
    AP3 <--> DB3[("ap3_data\ndevice.db")]
    AP4 <--> DB4[("ap4_data\ndevice.db")]
    AP5 <--> DB5[("ap5_data\ndevice.db")]
```

---

## Project Directory Structure

```text
wireless-controller/
├── controller/                  # FastAPI REST API, service layer, gRPC client, config, exceptions
│   ├── api.py                   # FastAPI app factory, lifespan monitor startup, routes, error handlers
│   ├── config.py                # ControllerSettings loaded from WLC_* environment variables
│   ├── config_service.py        # Configuration validation, SQLite persistence, gRPC push & resync
│   ├── db_session.py            # Explicit BEGIN IMMEDIATE write / read SQLite transaction helpers
│   ├── device_service.py        # AP onboarding via gRPC GetDeviceInfo, metadata CRUD, deletion
│   ├── event_service.py         # Event log retrieval with filtering & pagination
│   ├── exceptions.py            # Controller domain exception hierarchy
│   ├── grpc_client.py           # Stateless gRPC client wrapping DeviceService RPCs
│   ├── main.py                  # Uvicorn entry point for the controller service
│   ├── schemas.py               # Pydantic request/response models
│   └── status_service.py        # Echo health checking, status history, summary, AsyncHealthMonitor
├── database/                    # Controller SQLite connection, schema, migrations & CRUD modules
│   ├── configurations.py        # CRUD helpers for device_configurations
│   ├── db.py                    # SQLite path resolution & connection factory (PRAGMA foreign_keys=ON)
│   ├── device_status.py         # CRUD helpers for device_status
│   ├── devices.py               # CRUD helpers for devices
│   ├── event_logs.py            # CRUD helpers for event_logs
│   ├── init_db.py               # Transactional DB initialization & migration runner
│   ├── schema.py                # Controller table definitions, indexes & safe migrations
│   └── status_history.py        # CRUD helpers for device_status_history
├── devices/                     # Simulated AP agent (gRPC server + independent device SQLite DB)
│   ├── db.py                    # Device-side SQLite connection utilities
│   ├── grpc_server.py           # DeviceServiceServicer implementation & server lifecycle
│   ├── main.py                  # Container entry point reading DEVICE_* / AP* environment variables
│   ├── schema.py                # Device-side tables (device_identity, applied_configuration)
│   └── store.py                 # Local device persistence & validation logic
├── docs/
│   └── FRONTEND_INTEGRATION.md  # REST contract and same-origin proxy notes for the React UI
├── frontend/                    # React + Vite + Bootstrap 5.3 web dashboard
│   ├── Dockerfile               # 2-stage build: Node 22 build stage -> Nginx 1.27 Alpine runtime
│   ├── index.html               # HTML shell and page title
│   ├── nginx.conf               # SPA try_files fallback + /api/ and /health reverse proxy
│   ├── package.json             # Frontend dependencies and Vite scripts
│   ├── vite.config.js           # Local Vite dev server (:5173) & backend proxy rules
│   └── src/
│       ├── components/          # Reusable UI (Sidebar, Topbar, DataTable, PaginationBar, StatCard, etc.)
│       ├── layouts/             # DashboardLayout with auto-refresh & backend connectivity bar
│       ├── pages/               # Dashboard, AccessPoints, Configuration, EventLogs, NotFound
│       ├── services/            # Axios client (api.js) & REST wrappers
│       └── utils/               # API error parser, timestamp formatters, SweetAlert2 helpers
├── proto/
│   ├── wlc.proto                # Protocol Buffers v3 service and message contract
│   ├── wlc_pb2.py               # Generated protobuf message classes
│   └── wlc_pb2_grpc.py          # Generated gRPC client stub & server base classes
├── scripts/
│   └── generate_proto.sh        # Compiles proto/wlc.proto using grpc_tools.protoc
├── tests/                       # Automated pytest suite covering DB, gRPC, services, and REST API
├── Dockerfile.controller        # Controller Python 3.12 container image
├── Dockerfile.device            # Simulated AP device Python 3.12 container image
├── docker-compose.yml           # 7-container orchestration, explicit env mapping, bridge net, volumes
├── pytest.ini                   # Pytest configuration
├── requirements.txt             # Runtime Python dependencies for controller
├── requirements-dev.txt         # Runtime + test dependencies (pytest, httpx)
└── README.md
```

---

## Prerequisites

For running the full containerized stack:
- **Git**
- **Docker Desktop** (macOS/Windows) or **Docker Engine** (Linux)
- **Docker Compose v2** (`docker compose`)
- A modern web browser (Chrome, Firefox, Edge, or Safari)

For optional local development or running the Python test suite outside Docker:
- **Python 3.12** (with `venv`)
- **Node.js 22+** and **npm** (for local Vite dev server)

---

## Environment Configuration

1. Clone the repository:

```bash
git clone https://github.com/TharunSubramanian1806/Wireless-Controller.git
cd Wireless-Controller
```

2. Create a `.env` file in the repository root (`docker-compose.yml` uses explicit `${VARIABLE}` interpolation without inline fallbacks, so all required variables must be present in `.env`):

```dotenv
# 1. Controller REST API Configuration
WLC_REST_HOST=0.0.0.0
WLC_REST_PORT=8000
CONTROLLER_HOST_PORT=8000

# 2. Controller gRPC Configuration
WLC_DEVICE_GRPC_PORT=50051
WLC_GRPC_TIMEOUT_SECONDS=5.0

# 3. Database Configuration
WLC_DB_PATH=/data/wireless_controller.db

# 4. Health Monitoring Configuration
WLC_HEALTH_CHECK_INTERVAL_SECONDS=60.0
WLC_ECHO_TIMEOUT_SECONDS=5.0
WLC_OFFLINE_FAILURE_THRESHOLD=2

# 5. Configuration Validation
WLC_MIN_TX_POWER_DBM=0.0
WLC_MAX_TX_POWER_DBM=30.0

# 6. Docker Network Configuration
WLC_NET_SUBNET=172.28.0.0/24
WLC_NET_GATEWAY=172.28.0.1
CONTROLLER_STATIC_IP=172.28.0.10

# 7. Frontend Configuration
FRONTEND_PORT=3000
VITE_API_BASE_URL=/api

# 8. Shared Access Point Configuration
DEVICE_GRPC_HOST=0.0.0.0
DEVICE_GRPC_PORT=50051
DEVICE_DB_PATH=/data/device.db

# 9. AP-1 Configuration
AP1_ID=ap-01
AP1_NAME=ap-1
AP1_MAC=AA:BB:CC:DD:EE:01
AP1_TYPE=WiFi6-AP
AP1_LOCATION=Floor-1
AP1_IP=172.28.0.11

# 10. AP-2 Configuration
AP2_ID=ap-02
AP2_NAME=ap-2
AP2_MAC=AA:BB:CC:DD:EE:02
AP2_TYPE=WiFi6-AP
AP2_LOCATION=Floor-2
AP2_IP=172.28.0.12

# 11. AP-3 Configuration
AP3_ID=ap-03
AP3_NAME=ap-3
AP3_MAC=AA:BB:CC:DD:EE:03
AP3_TYPE=WiFi6E-AP
AP3_LOCATION=Lobby
AP3_IP=172.28.0.13

# 12. AP-4 Configuration
AP4_ID=ap-04
AP4_NAME=ap-4
AP4_MAC=AA:BB:CC:DD:EE:04
AP4_TYPE=WiFi6-AP
AP4_LOCATION=Lab-A
AP4_IP=172.28.0.14

# 13. AP-5 Configuration
AP5_ID=ap-05
AP5_NAME=ap-5
AP5_MAC=AA:BB:CC:DD:EE:05
AP5_TYPE=WiFi6E-AP
AP5_LOCATION=Lab-B
AP5_IP=172.28.0.15
```

> **Security Note:** `.env` is listed in `.gitignore` and `.dockerignore`. Never commit your local `.env` file or place real secrets/credentials in version control.

---

## Running with Docker Compose

Validate the Compose configuration first, then build and start all containers in detached mode:

```bash
docker compose config
docker compose up --build -d
```

When executed, Docker Compose:
1. Builds images from `Dockerfile.controller`, `Dockerfile.device`, and `frontend/Dockerfile` (compiling gRPC stubs in Python images and bundling the Vite React app into Nginx).
2. Creates the `wlc_net` bridge network (`172.28.0.0/24`) with static IP assignments.
3. Creates and starts all **7 containers**, mapping only the environment variables each service needs.
4. Attaches 6 named Docker volumes (`controller_data` and `ap1_data`–`ap5_data`) so all SQLite databases persist across restarts.

### Container Overview

| Service | Container Name | Static IP (`wlc_net`) | Exposed / Mapped Port | Responsibility |
|---|---|---|---|---|
| `controller` | `wlc-controller` | `172.28.0.10` | `8000:8000` | FastAPI REST API, controller services, SQLite DB, gRPC client, background Echo monitor |
| `ap-1` | `wlc-ap-1` | `172.28.0.11` | `50051/tcp` (internal) | Simulated AP 1 (`ap-01`) gRPC server + local `device.db` |
| `ap-2` | `wlc-ap-2` | `172.28.0.12` | `50051/tcp` (internal) | Simulated AP 2 (`ap-02`) gRPC server + local `device.db` |
| `ap-3` | `wlc-ap-3` | `172.28.0.13` | `50051/tcp` (internal) | Simulated AP 3 (`ap-03`) gRPC server + local `device.db` |
| `ap-4` | `wlc-ap-4` | `172.28.0.14` | `50051/tcp` (internal) | Simulated AP 4 (`ap-04`) gRPC server + local `device.db` |
| `ap-5` | `wlc-ap-5` | `172.28.0.15` | `50051/tcp` (internal) | Simulated AP 5 (`ap-05`) gRPC server + local `device.db` |
| `frontend` | `wlc-frontend` | Dynamic on `wlc_net` | `3000:80` | Nginx serving React dashboard + proxying `/api/` and `/health` to `controller:8000` |

Once running, open the **Access Points** page in the UI and onboard any of the 5 simulated APs using its static Docker IP (`172.28.0.11` through `172.28.0.15`) and gRPC port `50051`.

---

## Accessing the Application

| Target | URL | Description |
|---|---|---|
| **Web Dashboard** | `http://localhost:3000` | Main React dashboard served by Nginx |
| **Health (via Nginx)** | `http://localhost:3000/health` | Same-origin proxied controller health JSON |
| **Devices API (via Nginx)** | `http://localhost:3000/api/devices` | Same-origin proxied REST endpoint |
| **Controller API (Direct)** | `http://localhost:8000` | Direct Uvicorn/FastAPI host binding |
| **Controller Health (Direct)** | `http://localhost:8000/health` | Direct controller health check |
| **Swagger UI** | `http://localhost:8000/docs` | Interactive OpenAPI documentation to inspect schemas and test endpoints directly |

**About Swagger UI (`http://localhost:8000/docs`):** FastAPI automatically generates OpenAPI docs organized into five tags: **Health**, **AP Management**, **Configuration**, **Health Monitoring**, and **Event Logs**. You can expand any endpoint, click **Try it out**, and execute real HTTP requests against the controller.

---

## REST API Documentation

All error responses use a consistent JSON format (`ErrorResponseModel`):

```json
{
  "error": "ERROR_CODE",
  "message": "Human-readable explanation",
  "details": null
}
```

### 1. Health

#### `GET /health`
Checks controller API liveness, SQLite database connectivity, background `AsyncHealthMonitor` state, and total registered devices.

- **Response (`200 OK`):**
  ```json
  {
    "status": "ok",
    "database": "connected",
    "health_monitor": "running",
    "total_devices": 5
  }
  ```

---

### 2. AP Management

#### `POST /api/devices`
Onboards an AP by connecting to `<management_ip>:<grpc_port>` over gRPC, calling `GetDeviceInfo` (and `GetConfiguration` if available), checking uniqueness, and saving the AP in controller SQLite.

- **Request Body:**
  ```json
  {
    "management_ip": "172.28.0.11",
    "grpc_port": 50051
  }
  ```
- **Response (`201 Created`):** Returns a `DeviceResponse` object (`device_id`, `device_uid`, `device_name`, `management_ip`, `grpc_port`, `mac_address`, `location`, `device_type`, `container_id`, `status`, `consecutive_failures`, `last_heartbeat`, `sync_status`, `desired_version`, `applied_version`, `created_at`).
- **Errors:** `400` (`INVALID_DEVICE`), `409` (`DEVICE_ALREADY_EXISTS`), `422` (`VALIDATION_ERROR`), `502` (`INVALID_DEVICE_RESPONSE` / `GRPC_COMMUNICATION_ERROR`), `503` (`DEVICE_UNREACHABLE`).

#### `GET /api/devices`
Lists all registered APs ordered by `device_id`.

- **Response (`200 OK`):** `{ "devices": [ ...DeviceResponse ], "total": 5 }`

#### `GET /api/devices/{device_id}`
Retrieves details for a single AP.

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Response (`200 OK`):** `DeviceResponse`
- **Errors:** `404` (`DEVICE_NOT_FOUND`), `422` (`VALIDATION_ERROR`)

#### `PUT /api/devices/{device_id}`
Updates editable controller metadata (`device_name`, `mac_address`, `location`, `device_type`). Sending `management_ip` is rejected because `management_ip` is immutable after onboarding.

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Request Body (all fields optional):**
  ```json
  {
    "device_name": "ap-1",
    "mac_address": "AA:BB:CC:DD:EE:01",
    "location": "Floor-1",
    "device_type": "WiFi6-AP"
  }
  ```
- **Response (`200 OK`):** Updated `DeviceResponse`
- **Errors:** `400` (`IMMUTABLE_FIELD` / `INVALID_DEVICE`), `404` (`DEVICE_NOT_FOUND`), `409` (`DEVICE_ALREADY_EXISTS`), `422` (`VALIDATION_ERROR`)

#### `DELETE /api/devices/{device_id}`
Removes the AP registration from the controller database (cascading child configuration, status, and status-history rows; preserving event logs with `device_id = NULL` and logging `DEVICE_DELETED`).

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Response (`200 OK`):**
  ```json
  {
    "message": "Device 1 deleted.",
    "device_id": 1
  }
  ```
- **Errors:** `404` (`DEVICE_NOT_FOUND`)

---

### 3. Configuration

#### `GET /api/devices/{device_id}/configuration`
Returns the controller's saved desired configuration, synchronization metadata, and live applied configuration fetched from the AP via gRPC `GetConfiguration` (if reachable).

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Response (`200 OK`):** `ConfigurationResponse` containing `config_id`, `device_id`, `device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`, `desired_version`, `applied_version`, `sync_status`, `last_sync_error`, `last_synced_at`, `updated_at`, `live_reachable`, `live_config_version`, `live_updated_at`, and `live_configuration`.
- **Errors:** `404` (`DEVICE_NOT_FOUND` / `CONFIGURATION_NOT_FOUND`)

#### `PUT /api/devices/{device_id}/configuration`
Validates and stores desired configuration (`desired_version` incremented, initially marked `OUT_OF_SYNC`), pushes it via gRPC `ApplyConfiguration`, and marks `SYNCED` once the AP acknowledges the exact `desired_version`.

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Request Body (all fields optional; `management_ip` rejected if supplied):**
  ```json
  {
    "device_name": "ap-1",
    "mac_address": "AA:BB:CC:DD:EE:01",
    "ssid": "Campus-WLAN",
    "vlan_id": 100,
    "location": "Building-A",
    "device_type": "WiFi6-AP"
  }
  ```
- **Validation Rules:** `ssid` (`1`–`32` chars when non-empty), `vlan_id` (`1`–`4094`), `device_name` (`1`–`64` chars `[A-Za-z0-9._-]`), `mac_address` (`AA:BB:CC:DD:EE:FF` or hyphenated), `location` (`<= 128` chars), `device_type` (`<= 64` chars).
- **Response (`200 OK`):** `ConfigurationResponse` with `sync_status: "SYNCED"`.
- **Errors:** `400` (`IMMUTABLE_FIELD`), `404` (`DEVICE_NOT_FOUND`), `422` (`CONFIGURATION_VALIDATION_ERROR` / `VALIDATION_ERROR`), `502` (`CONFIGURATION_DELIVERY_FAILED`), `503` (`DEVICE_UNREACHABLE`, retaining saved desired configuration in `details.configuration` for automatic retry when the AP comes back online).

---

### 4. Device Status, History & Dashboard Summary

#### `GET /api/devices/{device_id}/status`
Returns the latest operational health status for a device.

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Response (`200 OK`):**
  ```json
  {
    "device_id": 1,
    "device_name": "ap-1",
    "status": "ONLINE",
    "consecutive_failures": 0,
    "last_heartbeat": "2026-12-21T06:04:23.346454+00:00",
    "last_status_change": "2026-12-21T06:00:12.110023+00:00"
  }
  ```
- **Errors:** `404` (`DEVICE_NOT_FOUND`)

#### `GET /api/devices/{device_id}/history`
Returns newest-first status transition history from `device_status_history`.

- **Path Parameter:** `device_id` (`integer >= 1`)
- **Query Parameters:** `limit` (`1`–`500`, default `100`), `offset` (`>= 0`, default `0`)
- **Response (`200 OK`):** `{ "device_id": 1, "history": [ ... ], "total": ..., "limit": 100, "offset": 0 }`
- **Errors:** `404` (`DEVICE_NOT_FOUND`)

#### `GET /api/summary`
Returns aggregate counts across all registered devices for the Dashboard overview.

- **Response (`200 OK`):**
  ```json
  {
    "total_devices": 5,
    "online": 5,
    "offline": 0,
    "unknown": 0,
    "synced": 5,
    "out_of_sync": 0,
    "device_unreachable": 0
  }
  ```

---

### 5. Event Logs

#### `GET /api/events`
Returns newest-first controller and device audit events (`DEVICE_ONBOARDED`, `DEVICE_UPDATED`, `DEVICE_DELETED`, `CONFIG_UPDATED`, `CONFIG_APPLIED`, `CONFIG_RESYNCED`, `CONFIG_FAILED`, `STATUS_CHANGE`).

- **Query Parameters:** `device_id` (`>= 1`, optional), `event_type` (optional), `limit` (`1`–`500`, default `100`), `offset` (`>= 0`, default `0`)
- **Response (`200 OK`):** `{ "events": [ ... ], "total": ..., "limit": 100, "offset": 0 }`

---

## gRPC Communication

Controller-to-AP communication uses **gRPC** over HTTP/2 with strongly typed **Protocol Buffers** (`proto3`) defined in [proto/wlc.proto](proto/wlc.proto) (`package wlc`, `service DeviceService`). Using `.proto` contracts guarantees that the controller client (`controller/grpc_client.py`) and every AP server (`devices/grpc_server.py`) agree on exact field names, types, and RPC signatures, with fast binary serialization and explicit per-call deadlines.

### Implemented RPC Methods (`DeviceService`)

| RPC Method | Request Message | Response Message | Purpose |
|---|---|---|---|
| `GetDeviceInfo` | `DeviceInfoRequest` (`requester`) | `DeviceInfoResponse` (`device_id`, `device_name`, `mac_address`, `device_type`, `management_ip`, `location`, `config_version`) | Called during AP onboarding (`POST /api/devices`) to discover the device's identity and initial config version from its local SQLite DB. |
| `ApplyConfiguration` | `ApplyConfigurationRequest` (`desired_version`, `config: DeviceConfig`) | `ApplyConfigurationResponse` (`success`, `applied_version`, `updated_at`, `message`) | Pushes desired config from controller to AP. The AP validates, writes to its local SQLite DB, and returns `applied_version`. |
| `GetConfiguration` | `GetConfigurationRequest` (empty) | `GetConfigurationResponse` (`config: DeviceConfig`, `config_version`, `updated_at`) | Reads the AP's currently applied configuration and version directly from the AP's local SQLite DB. |
| `Echo` | `EchoRequest` (`sequence`, `timestamp_utc`) | `EchoResponse` (`alive`, `device_id`, `timestamp_utc`, `config_version`) | Periodic controller-initiated health check used by `StatusService` to track AP reachability. |

---

## Health Monitoring

Health monitoring is driven by the controller's `AsyncHealthMonitor` (`controller/status_service.py`), started during FastAPI lifespan startup:

- **Interval:** `WLC_HEALTH_CHECK_INTERVAL_SECONDS` (default **`60.0` seconds**). Checks all registered APs concurrently using `asyncio.gather` + worker threads.
- **Echo Timeout:** `WLC_ECHO_TIMEOUT_SECONDS` (default **`5.0` seconds**).
- **Offline Threshold:** `WLC_OFFLINE_FAILURE_THRESHOLD` (default **`2` consecutive failures**). A single failed Echo increments `consecutive_failures`; reaching `2` consecutive failures transitions the device to `OFFLINE` and appends entries to `device_status_history` and `event_logs`.
- **Online Recovery & Automatic Config Resync:** As soon as a subsequent `Echo` returns `alive=true`, `consecutive_failures` resets to `0`, the status transitions back to `ONLINE`, and if `device_configurations.sync_status` is `OUT_OF_SYNC` or `DEVICE_UNREACHABLE`, the controller immediately calls `resync_device()` to push the stored desired configuration via `ApplyConfiguration`.

### Availability vs. Configuration Sync Status

| Concept | Field | Possible Values | Meaning |
|---|---|---|---|
| **AP Availability** | `status` | `ONLINE`, `OFFLINE`, `UNKNOWN` | Whether the AP container responds to controller gRPC `Echo` checks. |
| **Config Sync State** | `sync_status` | `SYNCED`, `OUT_OF_SYNC`, `DEVICE_UNREACHABLE` | Whether the AP has persisted and acknowledged the controller's latest `desired_version`. |

---

## Database Design

The application uses a two-layer SQLite architecture so the controller never accesses an AP's database directly and each AP owns its local device state.

### 1. Controller Database (`/data/wireless_controller.db` via `controller_data` volume)

Defined in [database/schema.py](database/schema.py):

| Table | Purpose | Key Columns & Relationships |
|---|---|---|
| `devices` | Central inventory of onboarded APs | `device_id` (PK), `device_name` (UNIQUE), `device_uid` (partial unique index), `management_ip` (partial unique index), `grpc_port` (`50051`), `mac_address`, `location`, `device_type`, `container_id`, `created_at` |
| `device_configurations` | Desired config, version tracking & sync state | `config_id` (PK), `device_id` (UNIQUE FK → `devices.device_id` `ON DELETE CASCADE`), `ssid`, `vlan_id`, `mac_address`, `location`, `device_type`, `desired_version`, `applied_version`, `sync_status`, `last_sync_error`, `last_synced_at`, `updated_at` |
| `device_status` | Latest health state per AP | `device_id` (PK & FK → `devices.device_id` `ON DELETE CASCADE`), `status` (`ONLINE`/`OFFLINE`/`UNKNOWN`), `last_heartbeat`, `consecutive_failures`, `last_status_change` |
| `device_status_history` | Historical health transitions | `history_id` (PK), `device_id` (FK → `devices.device_id` `ON DELETE CASCADE`), `previous_status`, `new_status`, `reason`, `recorded_at` |
| `event_logs` | Controller & device audit trail | `event_id` (PK), `device_id` (nullable FK → `devices.device_id` `ON DELETE SET NULL`), `event_type`, `message`, `created_at` |

### 2. Per-AP Device Databases (`/data/device.db` via `ap1_data`–`ap5_data` volumes)

Defined in [devices/schema.py](devices/schema.py). Each AP initializes its own single-row tables on startup:

- `device_identity`: `id` (`CHECK (id = 1)`), `device_uid`, `device_name`, `mac_address`, `device_type`, `management_ip`, `location`, `initialized_at`
- `applied_configuration`: `id` (`CHECK (id = 1)`), `device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`, `config_version`, `updated_at`

### Persistent Storage

Docker Compose mounts 6 named volumes (`controller_data`, `ap1_data`, `ap2_data`, `ap3_data`, `ap4_data`, `ap5_data`) onto `/data` inside each container. Recreating or restarting containers (`docker compose down` followed by `docker compose up -d`) **preserves** all controller and AP SQLite data.

---

## Frontend Dashboard

Implemented in [frontend/src/App.jsx](frontend/src/App.jsx) using a persistent `DashboardLayout` (collapsible sidebar, top status bar with backend connectivity indicator, and 12-second auto-refresh plus manual refresh):

| Route | Page | Capabilities |
|---|---|---|
| `/` | **Dashboard** | 5 KPI summary cards (`Total`, `Online`, `Offline`, `Unknown`, `Configuration Sync`), Recharts AP Health Distribution donut chart, Configuration Synchronization progress bars (`SYNCED`, `OUT_OF_SYNC`, `DEVICE_UNREACHABLE`), Recent Events list, and full-width read-only AP Health & Status table. |
| `/access-points` | **Access Points** | Search and filter APs by status/type, onboard new APs via Management IP + gRPC port modal (`POST /api/devices`), inspect full AP details modal, edit AP metadata (`PUT /api/devices/{id}`), and delete APs with SweetAlert2 confirmation. |
| `/configuration` | **Configuration** | Select an AP, compare controller desired config (`desired_version`) vs. live AP state (`applied_version`, `sync_status`, last error), edit `device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, and `device_type` (with locked/immutable `management_ip`), and push updates via gRPC. |
| `/events` | **Event Logs** | Two tabs with arrow-based pagination (10 rows/page): **Controller Event Logs** (search, filter by device/event type, sort newest/oldest) and **Device Status History** (per-AP `ONLINE`/`OFFLINE` transition log with reasons). |

---

## Testing

Test settings are configured in [pytest.ini](pytest.ini) (`pythonpath = .`, `testpaths = tests`), and test dependencies (`pytest`, `httpx`) are listed in [requirements-dev.txt](requirements-dev.txt).

The `tests/` directory contains 13 test modules covering SQLite connection utilities, schema migrations, CRUD helpers, device SQLite persistence, gRPC client/server RPCs, `DeviceService`, `ConfigurationService`, `StatusService`, and FastAPI endpoints (`test_api.py`). Every test uses isolated temporary SQLite databases and never modifies development/Docker volumes.

To run the backend test suite locally:

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/pytest -q
```

Verified result on the current codebase (`./venv/bin/pytest -q`): `46 passed`.

To verify the frontend production bundle locally:

```bash
cd frontend
npm ci
npm run build
```

---

## Useful Docker Commands

| Command | Purpose |
|---|---|
| `docker compose config` | Validate `docker-compose.yml` and inspect resolved `.env` values |
| `docker compose up --build -d` | Build/rebuild images and start all 7 containers in the background |
| `docker compose ps` | Check running state and port mappings for all containers |
| `docker compose logs -f` | Stream live logs from all containers |
| `docker compose logs controller` | Inspect FastAPI, gRPC client, and `AsyncHealthMonitor` logs |
| `docker compose logs frontend` | Inspect Nginx access and proxy logs |
| `docker compose restart` | Restart running containers |
| `docker compose images` | List images built/used by Compose services |
| `docker compose down` | Stop and remove containers and network while **keeping** database volumes |
| `docker compose down -v` | Stop containers and **permanently delete all named SQLite volumes (`controller_data`, `ap1_data`–`ap5_data`)** |

> **Warning:** Only run `docker compose down -v` when you intentionally want a clean reset of every controller and AP database.

---

## Troubleshooting

- **Port `3000` or `8000` already in use:** Stop any local Uvicorn/Vite processes or change `FRONTEND_PORT` / `CONTROLLER_HOST_PORT` in `.env`, then run `docker compose up -d`.
- **Missing variable warnings from `docker compose config`:** `docker-compose.yml` expects every `${VARIABLE}` in `.env` without default fallbacks. Verify `.env` contains all 13 sections listed in [Environment Configuration](#environment-configuration).
- **Frontend loads, but shows disconnected / empty API data:** Check `docker compose ps` and `docker compose logs controller` to confirm `wlc-controller` is running on port `8000` on `wlc_net`, and verify `curl -s http://localhost:3000/health`.
- **Nginx proxy errors (`502 Bad Gateway`):** Ensure `wlc-controller` is running (`docker compose restart controller`) and both `frontend` and `controller` are attached to `wlc_net`.
- **Controller fails to onboard or reach an AP (`503 DEVICE_UNREACHABLE`):** Confirm the target AP container (`ap-1`..`ap-5`) is up (`docker compose ps`), that you entered its `wlc_net` static IP (`172.28.0.11`–`172.28.0.15`) and port `50051`, and check `docker compose logs ap-1`.
- **AP marked `OFFLINE`:** If an AP container is stopped (`docker compose stop ap-1`), `AsyncHealthMonitor` marks it `OFFLINE` after `2` failed Echo checks (`~120s` at the default `60s` interval). Start it again (`docker compose start ap-1`) and wait up to `60s` for Echo recovery and automatic config resync.
- **Database data appears reset:** Ensure you did not run `docker compose down -v` or mount a different `WLC_DB_PATH` / `DEVICE_DB_PATH`. Check existing volumes with `docker volume ls`.

---

## Deployment (Ubuntu Cloud VM)

The current repository is configured for **local Docker Compose execution** (HTTP on `localhost:3000` and `localhost:8000`). To deploy on an Ubuntu VM:

1. **Install Docker & Compose:** Install Docker Engine and the `docker compose` plugin on Ubuntu.
2. **Clone & Configure `.env`:** Clone the repository, create `.env` with your production-ready intervals/ports, and ensure `controller_data` and `ap1_data`–`ap5_data` volumes reside on backed-up persistent disk storage.
3. **Restrict Direct Ports:** Only expose ports `80`/`443` publicly via a host reverse proxy (such as host Nginx or Caddy with Let's Encrypt TLS) forwarding to `127.0.0.1:3000`, and restrict firewall access (`ufw`) so port `8000` and internal gRPC ports are not publicly exposed.
4. **Configure Domain & HTTPS:** Terminate TLS at your VM reverse proxy for your domain before routing traffic to `wlc-frontend`.

---

## Future Enhancements

- Integration with physical Wi-Fi Access Points or external hardware agents.
- Authentication, session management, and role-based access control (Admin / Operator / Viewer).
- Extended wireless configuration profiles (RF channel, transmit power, channel width, multiple SSIDs).
- Telemetry charts, alerting/webhook notifications, and metrics export.
- Multi-controller high availability or larger-scale fleet orchestration.

---

## License and Contribution

No `LICENSE` file is currently included in this repository. All rights remain with the repository author unless a license is added.

### Contributing

1. Fork the repository and create a feature branch:
   ```bash
   git checkout -b feature/your-change
   ```
2. Make focused changes without committing `.env` or local SQLite artifacts.
3. Run the backend test suite (`./venv/bin/pytest -q`) and frontend build (`cd frontend && npm run build`).
4. Commit your changes and open a Pull Request against `main`.
