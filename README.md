# MedAssist — QuikDB deployment demo

A minimal Python hospital staff login page. Docker runs the application, Nginx provides a stable URL, and a Python script performs blue-green deployment with health checks. All application data is simulated; there is no database, real authentication or medical AI. The Python app uses only the standard library.

## Requirements

- Python 3.9+ on your computer
- Docker with the Compose v2 plugin (Docker Desktop on Mac is sufficient)
- Internet for the initial Docker base image downloads (unless already cached)
- Local port 8080 available

Run commands from this folder. This single-user demo uses localhost only.

## Run the demo

```bash
python3 deploy.py init
```

Open http://localhost:8080 and sign in with `doctor` / `demo123`. The version is displayed at the bottom. In a second terminal, use `curl -i http://localhost:8080/health` or refresh the browser to check availability.

### Successful update

```bash
python3 deploy.py deploy 2.0.0
curl http://localhost:8080/version
```

Nginx moves traffic from blue to green only after the candidate passes its health check. The previous container remains running.

### Broken candidate: reject before switching

```bash
python3 deploy.py deploy 3.0.0 --broken
curl http://localhost:8080/version
```

The new candidate returns HTTP 503. Traffic stays on version 2.0.0. The deployment command exits with code 1, as expected for a failed release.

### Failure after traffic switches: actual rollback

```bash
python3 deploy.py deploy 4.0.0 --fail-after-switch
curl http://localhost:8080/version
```

The candidate passes its initial checks, traffic switches, and the script simulates a runtime failure. The post-switch check detects the failure and reconfigures Nginx to route back to version 2.0.0. A failed deployment exits with code 1 even when recovery succeeds. This is deliberately injected for the demo, not a real application bug.

### Inspect or stop

```bash
docker compose ps
docker compose logs --tail=30
# Stop all services:
docker compose down
```
