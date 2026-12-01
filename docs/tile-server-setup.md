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
| Tailscale IP | `100.98.137.78` (works from any network) |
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
from pathlib import Path

IMAGERY_DIR = Path.home() / "imagery"
TILE_BASE = "https://tiles.sniffertools.dev"

app = FastAPI(title="Sniffer Tools Tile Server")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

cog = TilerFactory()
app.include_router(cog.router, prefix="/tiles", tags=["Cloud Optimized GeoTIFF"])
add_exception_handlers(app, DEFAULT_STATUS_CODES)

@app.get("/imagery")
def list_imagery():
    if not IMAGERY_DIR.exists():
        return []
    files = sorted(IMAGERY_DIR.glob("*.tif")) + sorted(IMAGERY_DIR.glob("*.tiff"))
    return [
        {
            "name": f.stem,
            "filename": f.name,
            "tile_url": f"{TILE_BASE}/tiles/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}.png?url=file://{f}"
        }
        for f in files
    ]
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
https://tiles.sniffertools.dev/tiles/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=file:///home/sniffertools/imagery/filename.tif
```

> **Note:** The route structure is `prefix(/tiles) + route(/tiles/WebMercatorQuad/{z}/{x}/{y})` — the double `/tiles/tiles/` is correct. The `WebMercatorQuad` tile matrix set is required.

**Info endpoint (returns bounds, CRS, etc.):**
```
https://tiles.sniffertools.dev/tiles/info?url=file:///home/sniffertools/imagery/filename.tif
```

**Imagery listing endpoint:**
```
https://tiles.sniffertools.dev/imagery
```
Returns JSON array of `{name, filename, tile_url}` for all `.tif` files in `~/imagery/`.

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

**Converting a GeoTIFF to COG (run on Mac using QGIS's bundled GDAL):**
```bash
/Applications/QGIS.app/Contents/MacOS/gdal_translate -of COG -co COMPRESS=DEFLATE -co BIGTIFF=YES \
  "/path/to/input.tiff" \
  "/path/to/output_COG.tif"
```

> **Note:** Use `-co BIGTIFF=YES` if the source or output file is larger than 4GB. QGIS's GDAL is at `/Applications/QGIS.app/Contents/MacOS/gdal_translate` — Homebrew GDAL no longer supports Intel Mac.

**Copy COG to Pi:**
```bash
scp "/path/to/output_COG.tif" sniffertools@192.168.0.216:/home/sniffertools/imagery/
```

**Imagery on Pi (confirmed working):**
- `Chiquita_Canyon_Landfill_COG.tif` — Jan 28, 2026 orthomosaic, Chiquita Canyon Landfill

---

## Flight Planner Integration

The imagery picker dropdown in the sidebar automatically fetches available datasets from `tiles.sniffertools.dev/imagery` on page load. Selecting a dataset and clicking **Load** tiles the imagery on the map and auto-zooms to its extent.

The **Custom URL** section (collapsed by default) accepts any XYZ tile URL for manual entry.

The flight planner fetches COG bounds from the TiTiler `/tiles/info` endpoint to auto-zoom after loading.

---

## Websites Used

| Service | URL | Purpose |
|---------|-----|---------|
| Cloudflare | cloudflare.com | DNS + tunnel management |
| TiTiler docs | developmentseed.org/titiler | Tile server reference |
| Railway | railway.app | Flight planner app hosting |
| Flight planner (live) | sniffer-flight-planner-production.up.railway.app | Production app |
