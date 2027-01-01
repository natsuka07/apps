"""Modernized GUI entry point for Phigros Autoplay Script (v2.0)."""

import configparser
import json
from pathlib import Path
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from typing import Optional

try:
    import ttkbootstrap as ttk
except ImportError:
    from tkinter import ttk  # type: ignore[no-redef]

from algo import algo1, algo2
from algo.algo_base import TouchEvent
from chart import Chart
from control import DeviceController, list_adb_devices
from extractor import extract_apk, import_chart_json
from solve import export_to_json, load_from_json, scale_schedule

TRACKS_DIR = Path("./Assets/Tracks")
CONFIG_PATH = Path("./config.ini")


class App(ttk.Frame):
    def __init__(self, master: tk.Tk):
        super().__init__(master, padding=14)
        self.master = master
        self.version = "2.0.0"
        self.running = False
        self.start_time = 0.0
        self.active_controller: Optional[DeviceController] = None
        self.config = configparser.ConfigParser()

        self.master.title(f"Phigros Autoplay v{self.version}")
        self.master.minsize(460, 380)
        self.pack(fill="both", expand=True)

        self._build_ui()
        self.refresh_devices()
        self.load_songs()
        self.load_config()
        self.master.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        # Row 0: Chart sources
        top_bar = ttk.Frame(self)
        top_bar.pack(fill="x", pady=(0, 10))
        ttk.Button(top_bar, text="Extract APK / XAPK", command=self._on_extract_apk).pack(side="left", padx=(0, 6))
        ttk.Button(top_bar, text="Import Chart JSON", command=self._on_import_json).pack(side="left")

        # Row 1: ADB device selector
        dev_bar = ttk.Frame(self)
        dev_bar.pack(fill="x", pady=4)
        ttk.Label(dev_bar, text="ADB Device:", width=14).pack(side="left")
        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(dev_bar, state="readonly", textvariable=self.device_var)
        self.device_combo.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(dev_bar, text="Refresh", command=self.refresh_devices).pack(side="left")

        # Row 2: Sync mode
        sync_bar = ttk.Frame(self)
        sync_bar.pack(fill="x", pady=4)
        ttk.Label(sync_bar, text="Sync Mode:", width=14).pack(side="left")
        self.sync_mode = tk.IntVar(value=1)  # Default to Manual Sync (most reliable)
        ttk.Radiobutton(sync_bar, text="Manual (Space)", variable=self.sync_mode, value=1, command=self._on_sync_changed).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(sync_bar, text="Delay (Unpause)", variable=self.sync_mode, value=0, command=self._on_sync_changed).pack(side="left")

        # Row 3: Song & difficulty
        song_bar = ttk.Frame(self)
        song_bar.pack(fill="x", pady=4)
        ttk.Label(song_bar, text="Song ID:", width=14).pack(side="left")
        self.song_id = tk.StringVar()
        self.songs_combo = ttk.Combobox(song_bar, state="readonly", textvariable=self.song_id)
        self.songs_combo.pack(side="left", fill="x", expand=True)
        self.songs_combo.bind("<<ComboboxSelected>>", self._on_song_selected)

        diff_bar = ttk.Frame(self)
        diff_bar.pack(fill="x", pady=4)
        ttk.Label(diff_bar, text="Difficulty:", width=14).pack(side="left")
        self.difficulty = tk.StringVar()
        self.diff_combo = ttk.Combobox(diff_bar, state="readonly", textvariable=self.difficulty)
        self.diff_combo.pack(side="left", fill="x", expand=True)
        self.diff_combo.bind("<<ComboboxSelected>>", self._on_difficulty_selected)

        # Row 4: Algorithm
        algo_bar = ttk.Frame(self)
        algo_bar.pack(fill="x", pady=4)
        ttk.Label(algo_bar, text="Planner:", width=14).pack(side="left")
        self.algo_var = tk.StringVar(value="algo1")
        self.algo_combo = ttk.Combobox(algo_bar, state="readonly", textvariable=self.algo_var)
        self.algo_combo.pack(side="left", fill="x", expand=True)

        # Row 5: Delay / Live nudge
        delay_bar = ttk.Frame(self)
        delay_bar.pack(fill="x", pady=4)
        self.delay_lbl = ttk.Label(delay_bar, text="Delay (s):", width=14)
        self.delay_lbl.pack(side="left")
        self.delay_var = tk.DoubleVar(value=1.95)
        self.delay_spin = ttk.Spinbox(delay_bar, increment=0.01, from_=-100.0, to=100.0, textvariable=self.delay_var, width=10)
        self.delay_spin.pack(side="left")
        self.nudge_hint = ttk.Label(delay_bar, text="  (+ later / - earlier)")
        self.nudge_hint.pack(side="left")

        # Row 6: Mirror option
        self.mirror_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self, text="Mirror Mode (flips X, skips cache write)", variable=self.mirror_var).pack(anchor="w", pady=(6, 10))

        # Row 7: Action button
        self.go_btn = ttk.Button(self, text="Start", command=self.run)
        self.go_btn.pack(fill="x", pady=(0, 10))

        ttk.Separator(self, orient="horizontal").pack(fill="x", pady=4)
        self.status_lbl = ttk.Label(self, text="Ready. Select a chart and press Start.", wraplength=430)
        self.status_lbl.pack(anchor="w", pady=4)

        self._on_sync_changed()

    def refresh_devices(self) -> None:
        devices = list_adb_devices()
        self.device_combo["values"] = devices
        if devices and self.device_var.get() not in devices:
            self.device_var.set(devices[0])
        elif not devices:
            self.device_var.set("")

    def load_songs(self) -> None:
        if not TRACKS_DIR.exists():
            self.songs_combo["values"] = []
            return
        songs = sorted(p.name for p in TRACKS_DIR.iterdir() if p.is_dir())
        self.songs_combo["values"] = songs
        if songs and not self.song_id.get():
            self.song_id.set(songs[0])
            self._refresh_difficulties()

    def _refresh_difficulties(self) -> None:
        song = self.song_id.get()
        song_dir = TRACKS_DIR / song
        if not song or not song_dir.exists():
            self.diff_combo["values"] = []
            return
        diffs = sorted(
            p.name[6:-5]
            for p in song_dir.iterdir()
            if p.name.startswith("Chart_") and p.name.endswith(".json") and not p.name.endswith(".ans.json")
        )
        self.diff_combo["values"] = diffs
        if diffs and self.difficulty.get() not in diffs:
            self.difficulty.set(diffs[0])
        self._refresh_algos()

    def _refresh_algos(self) -> None:
        algos = ["algo1", "algo2"]
        chart_ans = TRACKS_DIR / self.song_id.get() / f"Chart_{self.difficulty.get()}.json.ans.json"
        if chart_ans.exists():
            algos.insert(0, "cached")
        self.algo_combo["values"] = algos
        if self.algo_var.get() not in algos:
            self.algo_var.set(algos[0])

    def load_config(self) -> None:
        if CONFIG_PATH.exists():
            self.config.read(CONFIG_PATH, encoding="utf-8")
        if not self.config.has_section("settings"):
            self.config.add_section("settings")
        sec = self.config["settings"]
        saved_song = sec.get("song_id")
        song_values = self.songs_combo["values"] or ()
        if saved_song and saved_song in song_values:
            self.song_id.set(saved_song)
            self._refresh_difficulties()

        saved_diff = sec.get("difficulty")
        diff_values = self.diff_combo["values"] or ()
        if saved_diff and saved_diff in diff_values:
            self.difficulty.set(saved_diff)
            self._refresh_algos()
        if "offset" in sec:
            self.delay_var.set(float(sec["offset"]))
        if "sync_mode" in sec:
            self.sync_mode.set(int(sec["sync_mode"]))
            self._on_sync_changed()
        if "mirror" in sec:
            self.mirror_var.set(sec.getboolean("mirror"))

    def save_config(self) -> None:
        sec = self.config["settings"]
        sec["song_id"] = self.song_id.get()
        sec["difficulty"] = self.difficulty.get()
        sec["offset"] = str(self.delay_var.get())
        sec["sync_mode"] = str(self.sync_mode.get())
        sec["mirror"] = str(self.mirror_var.get())
        with CONFIG_PATH.open("w", encoding="utf-8") as f:
            self.config.write(f)

    def _on_sync_changed(self) -> None:
        if self.sync_mode.get() == 0:
            self.delay_spin["state"] = "normal"
            self.status_lbl["text"] = "Delay sync: start song on phone, pause it, then click Start."
        else:
            self.delay_spin["state"] = "disabled"
            self.status_lbl["text"] = "Manual sync: click Start, then press Space as the first note hits."

    def _on_song_selected(self, _event: object) -> None:
        self._refresh_difficulties()

    def _on_difficulty_selected(self, _event: object) -> None:
        self._refresh_algos()

    def _on_extract_apk(self) -> None:
        apk = filedialog.askopenfilename(
            title="Select Phigros APK / XAPK / APKS",
            filetypes=[("Android Package", "*.apk *.xapk *.apks"), ("All files", "*.*")],
        )
        if not apk:
            return
        self.status_lbl["text"] = "Extracting charts from APK..."
        self.update()
        try:
            count = extract_apk(apk, output_root=".")
            self.load_songs()
            self.status_lbl["text"] = f"Extracted {count} chart files into ./Assets/Tracks."
        except Exception as exc:
            messagebox.showerror("Extraction Failed", str(exc))
            self.status_lbl["text"] = "APK extraction failed."

    def _on_import_json(self) -> None:
        chart_file = filedialog.askopenfilename(
            title="Select Phigros Chart JSON",
            filetypes=[("Chart JSON", "*.json")],
        )
        if not chart_file:
            return
        song_id = simpledialog.askstring("Song ID", "Enter song folder name (e.g. Glaciaxion):", parent=self.master)
        if not song_id:
            return
        diff = simpledialog.askstring("Difficulty", "Enter difficulty (EZ / HD / IN / AT):", initialvalue="IN", parent=self.master)
        if not diff:
            return
        try:
            dest = import_chart_json(chart_file, song_id.strip(), diff.strip())
            self.load_songs()
            self.song_id.set(song_id.strip())
            self._refresh_difficulties()
            self.difficulty.set(diff.strip())
            self._refresh_algos()
            self.status_lbl["text"] = f"Imported chart to {dest}."
        except Exception as exc:
            messagebox.showerror("Import Failed", str(exc))

    def _plan_chart(self) -> dict[int, list[TouchEvent]]:
        chart_path = TRACKS_DIR / self.song_id.get() / f"Chart_{self.difficulty.get()}.json"
        if not chart_path.exists():
            raise FileNotFoundError(f"Chart not found: {chart_path}")

        ans_path = Path(f"{chart_path}.ans.json")
        algo_choice = self.algo_var.get()
        if algo_choice == "cached" and ans_path.exists():
            with ans_path.open("r", encoding="utf-8") as f:
                return load_from_json(f)

        with chart_path.open("r", encoding="utf-8") as f:
            chart = Chart.from_dict(json.load(f))

        ans = algo1.solve(chart) if algo_choice == "algo1" else algo2.solve(chart)
        if not self.mirror_var.get():
            with ans_path.open("w", encoding="utf-8") as f:
                export_to_json(ans, f)
        return ans

    def run(self) -> None:
        if self.running:
            return
        self.save_config()

        try:
            self.status_lbl["text"] = "Planning touch events..."
            self.update()
            ans = self._plan_chart()
            if not ans:
                raise RuntimeError("Chart produced zero touch events.")

            serial = self.device_var.get() or None
            self.status_lbl["text"] = "Connecting to device via scrcpy..."
            self.update()
            ctl = DeviceController(serial=serial)
            self.active_controller = ctl

            scaled = scale_schedule(ans, ctl.device_size, mirror=self.mirror_var.get())
            schedule = sorted(scaled.items())
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            self.status_lbl["text"] = f"Error: {exc}"
            return

        if self.sync_mode.get() == 0:
            ctl.tap(ctl.device_size[0] // 2, ctl.device_size[1] // 2)
            self._playback_loop(ctl, schedule, start_time=time.perf_counter() + self.delay_var.get())
        else:
            self._prepare_manual_sync(ctl, schedule)

    def _prepare_manual_sync(self, ctl: DeviceController, schedule: list[tuple[int, list[TouchEvent]]]) -> None:
        self.status_lbl["text"] = "Ready! Press Space or click 'Trigger Now' when the first note hits."
        self.go_btn["text"] = "Trigger Now (Space)"

        def trigger(_event: object = None) -> None:
            self.master.unbind("<space>")
            first_ms = schedule[0][0]
            start_time = time.perf_counter() - first_ms / 1000.0 - 0.01
            self._playback_loop(ctl, schedule, start_time=start_time)

        self.go_btn["command"] = trigger
        self.master.bind("<space>", trigger)

    def _playback_loop(
        self,
        ctl: DeviceController,
        schedule: list[tuple[int, list[TouchEvent]]],
        start_time: float,
    ) -> None:
        self.running = True
        self.start_time = start_time
        nudge_var = tk.DoubleVar(value=0.0)

        prev_delay_lbl = self.delay_lbl["text"]
        prev_delay_var = self.delay_spin["textvariable"]
        prev_delay_state = str(self.delay_spin["state"])

        def stop() -> None:
            self.running = False

        def nudge_later(_e: object = None) -> None:
            self.start_time += 0.01
            nudge_var.set(round(nudge_var.get() + 0.01, 2))

        def nudge_earlier(_e: object = None) -> None:
            self.start_time -= 0.01
            nudge_var.set(round(nudge_var.get() - 0.01, 2))

        self.go_btn["text"] = "Cancel"
        self.go_btn["command"] = stop
        self.delay_lbl["text"] = "Live Nudge (s):"
        self.delay_spin["state"] = "normal"
        self.delay_spin["textvariable"] = nudge_var
        self.delay_spin.bind("<<Increment>>", nudge_later)
        self.delay_spin.bind("<<Decrement>>", nudge_earlier)
        self.master.bind("<Up>", nudge_later)
        self.master.bind("<Down>", nudge_earlier)
        self.status_lbl["text"] = "Playing..."

        idx = 0
        total = len(schedule)

        print(f"[debug] device={ctl.device_size} frames={total} first={schedule[0][0]}ms last={schedule[-1][0]}ms")
        print(f"[debug] first 3 events: {schedule[:3]}")
        
        try:
            while self.running and idx < total:
                self.update()
                now_ms = round((time.perf_counter() - self.start_time) * 1000.0)
                while idx < total and now_ms >= schedule[idx][0]:
                    for ev in schedule[idx][1]:
                        ctl.touch(int(ev.pos[0]), int(ev.pos[1]), ev.action.value, pointer_id=ev.pointer)
                    idx += 1
                if idx < total:
                    gap = (schedule[idx][0] - now_ms) / 1000.0
                    if gap > 0.004:
                        time.sleep(min(gap - 0.002, 0.005))
        finally:
            self.running = False
            ctl.close()
            self.active_controller = None

            self.delay_spin.unbind("<<Increment>>")
            self.delay_spin.unbind("<<Decrement>>")
            self.master.unbind("<Up>")
            self.master.unbind("<Down>")
            self.delay_lbl["text"] = prev_delay_lbl
            self.delay_spin["textvariable"] = prev_delay_var
            self.delay_spin["state"] = prev_delay_state
            self.go_btn["text"] = "Start"
            self.go_btn["command"] = self.run
            self._refresh_algos()
            self.status_lbl["text"] = "Finished playback."

    def _on_close(self) -> None:
        self.running = False
        if self.active_controller is not None:
            self.active_controller.close()
        self.master.destroy()


if __name__ == "__main__":
    root = ttk.Window(themename="darkly") if hasattr(ttk, "Window") else tk.Tk()
    App(root)
    root.mainloop()
