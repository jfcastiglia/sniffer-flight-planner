# Imagery Uploader

A Windows desktop tool that converts a GeoTIFF to Cloud Optimized GeoTIFF (COG) on the Raspberry Pi and adds it to the TiTiler tile server — no GDAL installation needed on Windows.

## One-time Pi setup

SSH into the Pi and install GDAL:
```bash
ssh sniffertools@192.168.0.216
sudo apt install -y gdal-bin
```

## Windows setup

1. Install Python for Windows: https://python.org/downloads (check "Add to PATH")
2. Install the one dependency:
```
pip install paramiko
```
3. Run the tool:
```
python imagery_uploader.py
```

## Usage

1. Open the tool
2. Adjust Pi connection settings if needed (host/user/password)
3. Click **Browse…** and select your GeoTIFF (any size, including BigTIFF)
4. Click **Convert & Upload to Pi**
5. The tool will:
   - Upload the raw file to the Pi
   - Convert it to COG using GDAL on the Pi
   - Move the COG to `~/imagery/`
   - Restart TiTiler
6. The imagery will immediately appear in the flight planner dropdown

## USB storage on Pi

To store imagery on a USB drive instead of the SD card:

1. Plug the USB drive into the Pi
2. Find the device name: `lsblk`
3. Mount it permanently by adding to `/etc/fstab`:
   ```
   /dev/sda1  /home/sniffertools/imagery  ext4  defaults  0  2
   ```
4. If the drive is exFAT/NTFS (formatted on Windows):
   ```bash
   sudo apt install -y exfat-fuse   # for exFAT
   # then use: exfat  defaults  0  2  in fstab
   ```
5. Update `IMAGERY_DIR` in `titiler_app.py` if you use a different mount point

For large storage, a 1–2TB USB SSD works well on the Pi 4 and is fast enough for COG tile serving.
