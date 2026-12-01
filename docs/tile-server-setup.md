# Tile Server Infrastructure — Setup Reference

## Overview

This documents the tile server pipeline built to serve large GeoTIFF imagery to the Sniffer Flight Planner. The architecture is:

**Mac (flight planner) → tiles.sniffertools.dev → Cloudflare Tunnel → Raspberry Pi 4 (TiTiler)**

---

## Raspberry Pi 4

| Item | Value |
|------|-------|
| Hostname | `sniffertools` |
| Local IP | `192.168.0.216` |
| Username | `sniffertools` |
| Password | `sniffer` |
| OS | Raspberry Pi OS (Debian 13 Trixie, aarch64) |
| Python | 3.13.5 |

**SSH access:**
```bash
ssh sniffertools@192.168.0.216
```

**Imagery storage directory:**
```
/home/sniffertools/imagery/
```
Place Cloud Optimized GeoTIFF (.tif) files here for TiTiler to serve.

---

## TiTiler Tile Server

**What it is:** FastAPI-based COG tile server. Reads Cloud Optimized GeoTIFFs and serves XYZ tiles on demand via HTTP range requests — only fetches the viewport portion of the file, not the whole thing.

**App file:** `/home/sniffertools/titiler_app.py`

```python
from titiler.core.factory import TilerFactory
from titiler.core.errors import DEFAULT_STATUS_CODES, add_exception_handlers
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Sniffer Tools Tile Server")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
cog = TilerFactory()
app.include_router(cog.router, prefix="/tiles", tags=["Cloud Optimized GeoTIFF"])
add_exception_handlers(app, DEFAULT_STATUS_CODES)
```

**Virtual env:** `/home/sniffertools/titiler-env/`

**Systemd service:** `/etc/systemd/system/titiler.service` — auto-starts on boot

```ini
[Unit]
Description=TiTiler Tile Server
After=network.target

[Service]
User=sniffertools
WorkingDirectory=/home/sniffertools
ExecStart=/home/sniffertools/titiler-env/bin/uvicorn titiler_app:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

**Local URL (on Pi network):** `http://192.168.0.216:8000`

**API docs:** `https://tiles.sniffertools.dev/docs`

**Tile URL format for a COG file:**
```
https://tiles.sniffertools.dev/tiles/tiles/{z}/{x}/{y}.png?url=file:///home/sniffertools/imagery/filename.tif
```

---

## Cloudflare Tunnel

**What it is:** Exposes the Pi's local port 8000 publicly with HTTPS — no port forwarding, no static IP needed.

**Public hostname:** `tiles.sniffertools.dev`

**Tunnel name:** `sniffertools`

**Tunnel ID:** `7645c13d-c09d-4f14-b2ba-e7bc0de5172f`

**Config file:** `/etc/cloudflared/config.yml`

```yaml
tunnel: sniffertools
credentials-file: /etc/cloudflared/7645c13d-c09d-4f14-b2ba-e7bc0de5172f.json
ingress:
  - hostname: tiles.sniffertools.dev
    service: http://localhost:8000
  - service: http_status:404
```

**Systemd service:** `cloudflared.service` — auto-starts on boot

**Useful commands on Pi:**
```bash
sudo systemctl status titiler          # check tile server
sudo systemctl status cloudflared      # check tunnel
sudo systemctl restart titiler         # restart tile server
sudo journalctl -u titiler -f          # live logs
```

---

## Domain / DNS

| Item | Value |
|------|-------|
| Domain registrar | GoDaddy (main snifferrobotics.com site — do not touch) |
| `sniffertools.dev` managed by | Cloudflare (nameservers pointed from GoDaddy to Cloudflare) |
| DNS record | CNAME `tiles` → Cloudflare tunnel (auto-managed) |

---

## Imagery — Cloud Optimized GeoTIFF (COG)

**Why COG:** Standard GeoTIFF requires reading the whole file. COG has an internal tiled structure so TiTiler can fetch only the viewport tiles via HTTP range requests.

**Source file (to convert):**
```
/Users/james/Downloads/Chiquita_Canyon_Landfill_Jan_28_2026_GeoTIFF_WGS_84.tiff
```
- Format: BigTIFF (>4GB variant)
- Expected size: ~5.6 GB
- Status: Re-downloading (was truncated at ~3.37GB)

**COG conversion command (run on Mac after download completes):**
```bash
/Applications/QGIS.app/Contents/MacOS/gdal_translate -of COG -co COMPRESS=DEFLATE \
  "/Users/james/Downloads/Chiquita_Canyon_Landfill_Jan_28_2026_GeoTIFF_WGS_84.tiff" \
  "/Users/james/Downloads/Chiquita_Canyon_Landfill_COG.tif"
```

**Copy COG to Pi after conversion:**
```bash
scp "/Users/james/Downloads/Chiquita_Canyon_Landfill_COG.tif" \
    sniffertools@192.168.0.216:/home/sniffertools/imagery/
```

---

## Flight Planner Integration

The XYZ tile layer URL input in the flight planner sidebar accepts TiTiler tile URLs. Once a COG is on the Pi, paste the tile URL into the field and click **Load Tiles**.

**Next step:** Build an imagery picker UI that lists available datasets from the Pi automatically (query a `/imagery` endpoint, populate a dropdown, auto-fill the tile URL).

---

## Websites Used

| Service | URL | Purpose |
|---------|-----|---------|
| Cloudflare | cloudflare.com | DNS + tunnel management |
| TiTiler docs | developmentseed.org/titiler | Tile server reference |
| Railway | railway.app | Flight planner app hosting |
| Flight planner (live) | sniffer-flight-planner-production.up.railway.app | Production app |
