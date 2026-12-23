# Wireless LAN Controller (WLC) — Frontend Integration & Deployment Guide

> **Architecture Overview:** The controller runs FastAPI + SQLite + gRPC client (`172.28.0.10:8000` / `http://127.0.0.1:8000`), and each simulated AP container runs its own gRPC `DeviceService` server + independent local SQLite database (`/data/device.db`).

---

## 1. Backend Base URL & Swagger UI

- **REST API Base URL:** `http://127.0.0.1:8000`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **OpenAPI Schema:** `http://127.0.0.1:8000/openapi.json`

---

## 2. Same-Origin Proxy Routing (No CORS Needed)

Browser requests stay same-origin and do not require CORS middleware on the controller:
- In Docker (`http://localhost:3000`), Nginx proxies `/api/` and `/health` internally to `http://controller:8000`.
- In local Vite development (`http://localhost:5173`), `frontend/vite.config.js` proxies `/api` and `/health` to `http://localhost:8000`.

---

## 3. Starting with Docker Compose

```bash
docker compose up --build
```

This starts:
- `controller` (`172.28.0.10`, host port `8000:8000`, volume `controller_data:/data`)
- `ap-1` (`172.28.0.11:50051`, `DEVICE_ID=ap-01`, volume `ap1_data:/data`)
- `ap-2` (`172.28.0.12:50051`, `DEVICE_ID=ap-02`, volume `ap2_data:/data`)
- `ap-3` (`172.28.0.13:50051`, `DEVICE_ID=ap-03`, volume `ap3_data:/data`)
- `ap-4` (`172.28.0.14:50051`, `DEVICE_ID=ap-04`, volume `ap4_data:/data`)
- `ap-5` (`172.28.0.15:50051`, `DEVICE_ID=ap-05`, volume `ap5_data:/data`)

---

## 4. Generating Protobuf Stubs Locally (Outside Docker)

Generated `proto/wlc_pb2.py` and `proto/wlc_pb2_grpc.py` are excluded from Git and generated at build time:

```bash
PYTHON_BIN=./venv/bin/python sh scripts/generate_proto.sh
```

---

## 5. REST API Endpoints

| Method | Endpoint | Purpose | Success Code |
|---|---|---|---|
| `GET` | `/health` | Controller health, DB & monitor status | `200` |
| `POST` | `/api/devices` | Onboard device by `management_ip` (gRPC `GetDeviceInfo`) | `201` |
| `GET` | `/api/devices` | List all onboarded devices | `200` |
| `GET` | `/api/devices/{device_id}` | Retrieve device details | `200` |
| `PUT` | `/api/devices/{device_id}` | Update editable metadata (`management_ip` immutable) | `200` |
| `DELETE` | `/api/devices/{device_id}` | Remove device registration | `200` |
| `GET` | `/api/devices/{device_id}/status` | Retrieve health status & consecutive failure count | `200` |
| `GET` | `/api/devices/{device_id}/history` | Retrieve paginated status transition history | `200` |
| `GET` | `/api/summary` | Retrieve aggregate health & sync counts | `200` |
| `GET` | `/api/devices/{device_id}/configuration` | Desired controller config + live device config if reachable | `200` |
| `PUT` | `/api/devices/{device_id}/configuration` | Store desired config, increment version, push via gRPC `ApplyConfiguration` | `200` |
| `GET` | `/api/events` | Paginated/filtered event logs | `200` |

### Onboarding Request Example (`POST /api/devices`)
```json
{
  "management_ip": "172.28.0.11",
  "grpc_port": 50051
}
```
- Duplicate `management_ip` or `DEVICE_ID` returns `409 DEVICE_ALREADY_EXISTS`.
- Unreachable device returns `503 DEVICE_UNREACHABLE` with no partial DB record.

### Configuration Update Request Example (`PUT /api/devices/{device_id}/configuration`)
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
- `management_ip` cannot be modified (`400 IMMUTABLE_FIELD`).
- `sync_status` values: `SYNCED`, `OUT_OF_SYNC`, `DEVICE_UNREACHABLE`.
- If the device is unreachable, desired configuration is retained in SQLite (`503 DEVICE_UNREACHABLE`, `details.configuration` returned) and automatically resynchronized on the next successful `Echo` health check.
