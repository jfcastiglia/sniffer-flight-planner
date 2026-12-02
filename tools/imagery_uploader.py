"""
Sniffer Tools — Imagery Manager v1.1
Uploads, converts and manages GeoTIFF imagery on the Raspberry Pi tile server.

Requirements:
    pip install paramiko requests

The Pi must have gdal-bin installed:
    sudo apt install -y gdal-bin
"""

import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, ttk
import threading
import os
import paramiko
import urllib.request
import json

# ── Pi connection defaults (edit these or change them in the UI) ──────────────
PI_HOST      = "100.98.137.78"   # Tailscale IP — works on any network
PI_USER      = "sniffertools"
PI_PASS      = ""                # enter in the UI — do not hard-code here
UPLOAD_DIR   = "/home/sniffertools/uploads"
IMAGERY_DIR  = "/home/sniffertools/imagery"
TILE_API     = "https://tiles.sniffertools.dev"


class UploaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sniffer Tools — Imagery Manager")
        self.geometry("660x580")
        self.resizable(True, True)
        self.configure(bg="#1e2130")

        self._file_path = None
        self._running   = False
        self._build_ui()

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        # Title
        tk.Label(self, text="Sniffer Tools — Imagery Manager",
                 bg="#1e2130", fg="white",
                 font=("Helvetica", 14, "bold")).pack(padx=16, pady=(12, 4), anchor="w")

        # Pi settings frame
        frm = tk.LabelFrame(self, text="Pi Connection", bg="#1e2130", fg="#aaa",
                             font=("Helvetica", 9))
        frm.pack(fill="x", padx=16, pady=4)

        self._host_var = tk.StringVar(value=PI_HOST)
        self._user_var = tk.StringVar(value=PI_USER)
        self._pass_var = tk.StringVar(value=PI_PASS)

        for label, var, show in [("Host", self._host_var, ""),
                                  ("User", self._user_var, ""),
                                  ("Password", self._pass_var, "*")]:
            row = tk.Frame(frm, bg="#1e2130")
            row.pack(fill="x", padx=8, pady=2)
            tk.Label(row, text=f"{label}:", width=9, anchor="w",
                     bg="#1e2130", fg="#ccc").pack(side="left")
            tk.Entry(row, textvariable=var, show=show, bg="#2a2f42",
                     fg="white", insertbackground="white",
                     relief="flat", width=30).pack(side="left")

        # Tabs
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("TNotebook", background="#1e2130", borderwidth=0)
        style.configure("TNotebook.Tab", background="#2a2f42", foreground="#aaa",
                        padding=[12, 5], font=("Helvetica", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", "#2563eb")],
                  foreground=[("selected", "white")])

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=16, pady=8)

        self._upload_tab = tk.Frame(nb, bg="#1e2130")
        self._manage_tab = tk.Frame(nb, bg="#1e2130")
        nb.add(self._upload_tab, text="Upload")
        nb.add(self._manage_tab, text="Manage Imagery")
        nb.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_change(nb))

        self._build_upload_tab()
        self._build_manage_tab()

    def _build_upload_tab(self):
        p = self._upload_tab

        # File picker
        file_frm = tk.Frame(p, bg="#1e2130")
        file_frm.pack(fill="x", padx=0, pady=8)

        self._file_label = tk.Label(file_frm, text="No file selected",
                                    bg="#2a2f42", fg="#aaa", anchor="w",
                                    padx=8, relief="flat")
        self._file_label.pack(side="left", fill="x", expand=True, ipady=6)

        tk.Button(file_frm, text="Browse…", command=self._pick_file,
                  bg="#3a3f52", fg="white", relief="flat",
                  padx=12, pady=6).pack(side="left", padx=(8, 0))

        # Upload button
        self._upload_btn = tk.Button(p, text="Convert & Upload to Pi",
                                     command=self._start_upload,
                                     bg="#2563eb", fg="white",
                                     font=("Helvetica", 11, "bold"),
                                     relief="flat", pady=10)
        self._upload_btn.pack(fill="x", pady=4)

        # Progress bar
        self._progress_canvas = tk.Canvas(p, height=6, bg="#2a2f42",
                                          highlightthickness=0)
        self._progress_canvas.pack(fill="x")
        self._progress_bar = self._progress_canvas.create_rectangle(
            0, 0, 0, 6, fill="#2563eb", outline="")

        # Log
        tk.Label(p, text="Log", bg="#1e2130", fg="#aaa",
                 font=("Helvetica", 9)).pack(anchor="w", pady=(8, 0))
        self._log = scrolledtext.ScrolledText(p, height=10, bg="#12141c",
                                              fg="#d0d4e8", insertbackground="white",
                                              font=("Courier", 9), relief="flat",
                                              state="disabled")
        self._log.pack(fill="both", expand=True, pady=(2, 0))

    def _build_manage_tab(self):
        p = self._manage_tab

        # Toolbar
        toolbar = tk.Frame(p, bg="#1e2130")
        toolbar.pack(fill="x", pady=(8, 4))

        tk.Button(toolbar, text="↺ Refresh", command=self._load_imagery_list,
                  bg="#3a3f52", fg="white", relief="flat",
                  padx=10, pady=5).pack(side="left")

        self._delete_btn = tk.Button(toolbar, text="🗑 Delete Selected",
                                     command=self._delete_selected,
                                     bg="#dc2626", fg="white", relief="flat",
                                     padx=10, pady=5, state="disabled")
        self._delete_btn.pack(side="left", padx=(8, 0))

        self._manage_status = tk.Label(toolbar, text="", bg="#1e2130", fg="#aaa",
                                       font=("Helvetica", 9))
        self._manage_status.pack(side="left", padx=12)

        # Table
        cols = ("name", "size", "modified")
        style = ttk.Style()
        style.configure("Treeview", background="#12141c", foreground="#d0d4e8",
                        fieldbackground="#12141c", rowheight=24,
                        font=("Helvetica", 10))
        style.configure("Treeview.Heading", background="#2a2f42", foreground="#aaa",
                        font=("Helvetica", 9, "bold"))
        style.map("Treeview", background=[("selected", "#2563eb")])

        self._tree = ttk.Treeview(p, columns=cols, show="headings",
                                   selectmode="browse")
        self._tree.heading("name",     text="File name")
        self._tree.heading("size",     text="Size")
        self._tree.heading("modified", text="Modified")
        self._tree.column("name",     width=320, anchor="w")
        self._tree.column("size",     width=90,  anchor="e")
        self._tree.column("modified", width=140, anchor="center")
        self._tree.pack(fill="both", expand=True)
        self._tree.bind("<<TreeviewSelect>>",
                        lambda e: self._delete_btn.config(state="normal"))

        self._imagery_data = []

    def _on_tab_change(self, nb):
        if nb.index("current") == 1:
            self._load_imagery_list()

    # ── Manage tab logic ──────────────────────────────────────────────────────

    def _load_imagery_list(self):
        self._manage_status.config(text="Loading…")
        self._delete_btn.config(state="disabled")
        threading.Thread(target=self._fetch_imagery_list, daemon=True).start()

    def _fetch_imagery_list(self):
        try:
            url = f"{TILE_API}/imagery"
            req = urllib.request.Request(url, headers={"User-Agent": "SnifferImageryManager/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
            self.after(0, self._populate_table, data)
        except Exception as e:
            self.after(0, self._manage_status.config,
                       {"text": f"Error: {e}", "fg": "#ff6b6b"})

    def _populate_table(self, data):
        self._imagery_data = data
        for row in self._tree.get_children():
            self._tree.delete(row)
        for item in data:
            self._tree.insert("", "end", values=(
                item["filename"],
                f"{item['size_mb']} MB",
                item["modified"]
            ))
        count = len(data)
        self._manage_status.config(
            text=f"{count} file{'s' if count != 1 else ''} on Pi", fg="#aaa")

    def _delete_selected(self):
        sel = self._tree.selection()
        if not sel:
            return
        filename = self._tree.item(sel[0])["values"][0]
        if not messagebox.askyesno("Delete imagery",
                                   f"Permanently delete '{filename}' from the Pi?"):
            return
        self._manage_status.config(text="Deleting…", fg="#aaa")
        threading.Thread(target=self._do_delete, args=(filename,), daemon=True).start()

    def _do_delete(self, filename):
        try:
            url = f"{TILE_API}/imagery/{urllib.parse.quote(filename)}"
            req = urllib.request.Request(url, method="DELETE",
                                         headers={"User-Agent": "SnifferImageryManager/1.0"})
            with urllib.request.urlopen(req, timeout=10):
                pass
            self.after(0, self._manage_status.config,
                       {"text": f"Deleted {filename}", "fg": "#4ade80"})
            self.after(0, self._load_imagery_list)
        except Exception as e:
            self.after(0, self._manage_status.config,
                       {"text": f"Error: {e}", "fg": "#ff6b6b"})

    # ── Upload tab helpers ────────────────────────────────────────────────────

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title="Select GeoTIFF",
            filetypes=[("GeoTIFF", "*.tif *.tiff"), ("All files", "*.*")]
        )
        if path:
            self._file_path = path
            self._file_label.config(text=os.path.basename(path), fg="white")

    def _log_msg(self, msg):
        self._log.config(state="normal")
        self._log.insert("end", msg + "\n")
        self._log.see("end")
        self._log.config(state="disabled")

    def _set_progress(self, pct):
        self._progress_canvas.update_idletasks()
        w = self._progress_canvas.winfo_width()
        self._progress_canvas.coords(self._progress_bar, 0, 0, w * pct / 100, 6)

    def _set_ui_busy(self, busy):
        self._upload_btn.config(state="disabled" if busy else "normal")

    # ── Upload logic ─────────────────────────────────────────────────────────

    def _start_upload(self):
        if self._running:
            return
        if not self._file_path:
            messagebox.showwarning("No file", "Please select a GeoTIFF file first.")
            return
        self._running = True
        self._set_ui_busy(True)
        self._set_progress(0)
        threading.Thread(target=self._run_upload, daemon=True).start()

    def _run_upload(self):
        try:
            self._do_upload()
        except Exception as e:
            self.after(0, self._log_msg, f"ERROR: {e}")
        finally:
            self._running = False
            self.after(0, self._set_ui_busy, False)

    def _do_upload(self):
        host   = self._host_var.get().strip()
        user   = self._user_var.get().strip()
        passwd = self._pass_var.get()
        src    = self._file_path
        fname  = os.path.basename(src)
        stem   = os.path.splitext(fname)[0]
        if stem.endswith("_COG"):
            stem = stem[:-4]
        cog_name = f"{stem}_COG.tif"

        self.after(0, self._log_msg, f"Connecting to {host}…")
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(host, username=user, password=passwd, timeout=15)
        self.after(0, self._log_msg, "Connected.")

        self._ssh_run(ssh, f"mkdir -p {UPLOAD_DIR}")

        upload_path = f"{UPLOAD_DIR}/{fname}"
        self.after(0, self._log_msg, f"Uploading {fname}…")
        sftp = ssh.open_sftp()

        def progress(sent, total):
            pct = int(sent / total * 60)
            self.after(0, self._set_progress, pct)
            self.after(0, self._log_msg,
                       f"  {sent/1_048_576:.0f} / {total/1_048_576:.0f} MB")

        sftp.put(src, upload_path, callback=progress)
        sftp.close()
        self.after(0, self._log_msg, "Upload complete.")
        self.after(0, self._set_progress, 60)

        cog_path = f"{UPLOAD_DIR}/{cog_name}"
        self.after(0, self._log_msg, "Converting to Cloud Optimized GeoTIFF on Pi…")
        self.after(0, self._log_msg, "(this may take several minutes for large files)")
        cmd = (f"gdal_translate -of COG -co COMPRESS=DEFLATE -co BIGTIFF=YES "
               f"{upload_path} {cog_path}")
        exit_code = self._ssh_run_live(ssh, cmd)
        if exit_code != 0:
            raise RuntimeError("COG conversion failed — check log above.")
        self.after(0, self._set_progress, 85)

        self.after(0, self._log_msg, f"Moving {cog_name} to imagery folder…")
        self._ssh_run(ssh, f"mkdir -p {IMAGERY_DIR} && mv {cog_path} {IMAGERY_DIR}/{cog_name}")
        self.after(0, self._set_progress, 92)

        self._ssh_run(ssh, f"rm -f {upload_path}")

        self.after(0, self._log_msg, "Restarting TiTiler…")
        self._ssh_run(ssh, "sudo systemctl restart titiler")
        self.after(0, self._set_progress, 100)

        ssh.close()
        self.after(0, self._log_msg,
                   f"\n✓ Done! '{cog_name}' is now available in the flight planner.")

    def _ssh_run(self, ssh, cmd):
        _, stdout, stderr = ssh.exec_command(cmd)
        stdout.channel.recv_exit_status()
        for line in stderr.read().decode(errors="replace").strip().splitlines():
            self.after(0, self._log_msg, f"  {line}")

    def _ssh_run_live(self, ssh, cmd):
        chan = ssh.get_transport().open_session()
        chan.get_pty()
        chan.exec_command(cmd)
        buf = ""
        while True:
            if chan.recv_ready():
                chunk = chan.recv(4096).decode(errors="replace")
                buf += chunk
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if line:
                        self.after(0, self._log_msg, f"  {line}")
            if chan.exit_status_ready():
                break
        return chan.recv_exit_status()


import urllib.parse   # needed for _do_delete

if __name__ == "__main__":
    app = UploaderApp()
    app.mainloop()
