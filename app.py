import csv
from datetime import datetime
from io import BytesIO
from math import floor
import sys
from threading import Thread, local
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox

import requests
import customtkinter as ctk
from tkintermapview import TkinterMapView


PROVO = (40.230103, -111.65572)


LAYERS = {
    "Streets": ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "© OpenStreetMap contributors"),
    "Satellite": (
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "Esri, Maxar, Earthstar Geographics, GIS User Community",
    ),
}


class ScrollArea(ctk.CTkFrame):
    def __init__(self, master, *, horizontal=False):
        super().__init__(master, corner_radius=0, width=1, height=1)
        self.horizontal = horizontal
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, xscrollincrement=12,
                                yscrollincrement=12)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.content = ctk.CTkFrame(self.canvas, corner_radius=0, width=1, height=1)
        self.window = self.canvas.create_window(0, 0, window=self.content, anchor="nw")
        self._set_appearance_mode(ctk.get_appearance_mode())
        if horizontal:
            scrollbar = ctk.CTkScrollbar(self, orientation="horizontal", command=self.canvas.xview)
            scrollbar.grid(row=1, column=0, sticky="ew")
            self.canvas.configure(xscrollcommand=scrollbar.set)
        vertical_bar = ctk.CTkScrollbar(self, command=self.canvas.yview)
        vertical_bar.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=vertical_bar.set)
        self.grid_propagate(False)
        tk.Misc.bind(self.content, "<Configure>", self._update_region, add="+")
        self.canvas.bind("<Configure>", self._update_region)

    def _set_appearance_mode(self, mode):
        super()._set_appearance_mode(mode)
        if hasattr(self, "content"):
            self.canvas.configure(bg=self._apply_appearance_mode(self.content.cget("fg_color")))

    def _update_region(self, _event):
        if not self.horizontal:
            self.canvas.itemconfigure(self.window, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=self.canvas.bbox(self.window))


def resizable_pane(parent, height, minimum):
    pane = ctk.CTkFrame(parent, height=height)
    pane.pack(fill="x")
    pane.pack_propagate(False)
    handle = ctk.CTkLabel(parent, text="━━━", height=16, cursor="sb_v_double_arrow",
                          text_color=("gray45", "gray65"))
    handle.pack(fill="x", pady=(0, 4))
    drag_origin = None

    def start(event):
        nonlocal drag_origin
        current_height = pane.cget("height")
        drag_origin = (event.y_root, current_height, pane.winfo_height() / current_height)

    def resize(event):
        if drag_origin is not None:
            y, original_height, scale = drag_origin
            height = original_height + (event.y_root - y) / scale
            pane.configure(height=max(minimum, round(height)))

    handle.bind("<Button-1>", start)
    handle.bind("<B1-Motion>", resize)
    return pane


class JobsiteMap(TkinterMapView):
    def __init__(self, *args, **kwargs):
        self.workers = local()
        self.last_scroll = 0.0
        self.scroll_total = 0
        self.zoomed_this_gesture = False
        super().__init__(*args, **kwargs)

    def mouse_zoom(self, event):
        # Treat a burst of trackpad events, including its momentum, as one gesture.
        now = monotonic()
        if now - self.last_scroll > 0.25:
            self.scroll_total = 0
            self.zoomed_this_gesture = False
        self.last_scroll = now
        delta = {4: 12, 5: -12}.get(event.num, event.delta)
        self.scroll_total += delta
        if abs(self.scroll_total) >= 12 and not self.zoomed_this_gesture:
            self.zoomed_this_gesture = True
            step = 1 if self.scroll_total > 0 else -1
            self.set_zoom(round(self.zoom) + step, event.x / self.width, event.y / self.height)
        return "break"

    def fading_move(self):
        # Stop panning when the pointer is released.
        return

    def request_image_from_server(self, tile_server, zoom, x, y):
        # Each tile worker reuses its connection across requests.
        if not hasattr(self.workers, "session"):
            self.workers.session = requests.Session()
        url = tile_server.format(z=zoom, x=x, y=y)
        with self.workers.session.get(url, headers={"User-Agent": self.user_agent},
                                      timeout=(4, 8)) as response:
            response.raise_for_status()
            return BytesIO(response.content)

    def pre_cache(self):
        # Load tiles on demand so visible tiles get the available bandwidth.
        return


def main():
    app = ctk.CTk()
    app.title("Safeweather")
    app.geometry("780x680")
    app.minsize(440, 480)

    header = ctk.CTkFrame(app)
    header.pack(fill="x", padx=20, pady=16)
    header.columnconfigure(1, weight=1)
    ctk.CTkLabel(header, text="Safeweather", font=("", 24, "bold")).grid(row=0, column=0, padx=14, pady=10)
    location = ctk.StringVar(value="Provo, UT 84606")

    settings_panel = ctk.CTkFrame(header)
    settings_panel.columnconfigure(0, weight=1)
    setting_fields = [
        ("Work starts (24-hour HH:MM)", "07:00"),
        ("Work ends (24-hour HH:MM)", "17:00"),
        ("Crane wind speed (mph)", "40"),
        ("Roofing rain chance (%)", "20"),
        ("Minimum concrete temperature (°F)", "40"),
    ]
    setting_inputs = []
    hazard_checks = []
    for row, (label, default) in enumerate(setting_fields):
        value = ctk.StringVar(value=default)
        setting_inputs.append(value)
        ctk.CTkLabel(settings_panel, text=label).grid(row=row, column=0, sticky="w", padx=8)
        entry = ctk.CTkEntry(settings_panel, textvariable=value, width=75)
        entry.grid(row=row, column=1, padx=8, pady=2)
        if row >= 2:
            enabled = ctk.BooleanVar(value=True)
            hazard_checks.append((enabled, entry))
            ctk.CTkCheckBox(settings_panel, text="", variable=enabled, width=22,
                            checkbox_width=18, checkbox_height=18).grid(
                row=row, column=2, sticky="w", padx=(0, 8)
            )
    ctk.CTkLabel(settings_panel, text="Matching start and end times show all hours.").grid(
        row=len(setting_fields), column=0, columnspan=3, sticky="w", padx=8
    )
    settings_error = ctk.StringVar()
    error_label = ctk.CTkLabel(settings_panel, textvariable=settings_error,
                               justify="left", wraplength=315,
                               text_color=("#9c2828", "#ffadad"))

    def toggle_settings():
        if settings_panel.winfo_manager():
            settings_panel.grid_remove()
        else:
            settings_panel.grid(row=2, column=0, columnspan=4, sticky="e", padx=12, pady=(0, 8))

    ctk.CTkButton(header, text="Settings", width=85, command=toggle_settings).grid(
        row=0, column=3, padx=14
    )

    work_hours = None
    hazard_limits = None
    redraw = None
    forecast_csv_rows = None

    def update_settings(*_):
        nonlocal work_hours, hazard_limits
        start_text, end_text, *limit_texts = [value.get().strip() for value in setting_inputs]
        work_error = limit_error = ""
        try:
            start, end = (datetime.strptime(value, "%H:%M").time()
                          for value in (start_text, end_text))
        except ValueError:
            work_error = "Enter start and end times in 24-hour HH:MM format."
        else:
            if end < start:
                work_error = "Work end time must be at or after the start time."
        work_hours = None if work_error else (start, end)

        enabled_checks = [enabled.get() for enabled, _ in hazard_checks]
        for enabled, (_, entry) in zip(enabled_checks, hazard_checks):
            entry.configure(state="normal" if enabled else "disabled")
        try:
            limits = tuple(float(value) if enabled else None
                           for value, enabled in zip(limit_texts, enabled_checks))
            wind_limit, rain_limit, _ = limits
            if (any(limit is not None and not limit.is_integer() for limit in limits)
                    or (wind_limit is not None and wind_limit < 0)
                    or (rain_limit is not None and not 0 <= rain_limit <= 100)):
                raise ValueError
        except ValueError:
            limit_error = "Enter whole numbers. Use wind ≥ 0 and rain from 0 to 100."
            hazard_limits = None
        else:
            hazard_limits = limits
        settings_error.set("\n".join(filter(None, (work_error, limit_error))))
        if settings_error.get():
            error_label.grid(row=len(setting_fields) + 1, column=0, columnspan=3, sticky="w", padx=8)
        else:
            error_label.grid_remove()
        if redraw is not None:
            redraw()

    for value in setting_inputs:
        value.trace_add("write", update_settings)
    for enabled, _ in hazard_checks:
        enabled.trace_add("write", update_settings)
    update_settings()

    def save_csv():
        title = "Save as CSV"
        if forecast_csv_rows is None:
            messagebox.showinfo(title, "Load a forecast before exporting.", parent=app)
            return
        if work_hours is None or hazard_limits is None:
            messagebox.showinfo(title, "Correct the work hours or hazard limits in Settings.",
                                parent=app)
            return
        rows = list(forecast_csv_rows())
        if not rows:
            messagebox.showinfo(title, "No forecast hours match the work hours.", parent=app)
            return
        destination = filedialog.asksaveasfilename(
            parent=app, title=title, initialfile="safeweather-forecast.csv",
            defaultextension=".csv", filetypes=[("CSV files", "*.csv")],
        )
        if not destination:
            return
        try:
            with open(destination, "w", encoding="utf-8", newline="") as output:
                writer = csv.writer(output)
                writer.writerow([
                    "local_time", "timezone", "latitude", "longitude", "temperature_f",
                    "rain_chance_pct", "wind_mph", "hazard_checks_enabled", "hazards",
                ])
                writer.writerows(rows)
        except OSError as error:
            messagebox.showerror(title, f"Could not save the CSV.\n{error}", parent=app)

    menu_bar = tk.Menu(app)
    file_menu = tk.Menu(menu_bar, tearoff=False)
    file_menu.add_command(label="Save as CSV…", command=save_csv)
    menu_bar.add_cascade(label="File", menu=file_menu)
    app.configure(menu=menu_bar)

    footer = ctk.CTkFrame(app, fg_color="transparent")
    footer.pack(side="bottom", fill="x", padx=20, pady=(0, 12))
    ctk.CTkButton(footer, text="Save as CSV", command=save_csv).pack(side="right")

    page = ScrollArea(app)
    page.pack(fill="both", expand=True, padx=20, pady=(0, 8))
    map_area = resizable_pane(page.content, 250, 155)
    jobsite_map = JobsiteMap(map_area, width=400, height=260)
    jobsite_map.pack(fill="both", expand=True)
    jobsite_map.set_position(*PROVO)
    jobsite_map.set_zoom(12)
    jobsite_map.set_user_agent("Safeweather desktop (github.com/lab-matt/Weather_app)")
    canvas = jobsite_map.canvas

    def draw_pin(event):
        x, y = event.width / 2, event.height / 2
        canvas.delete("center_pin")
        tags = ("marker", "center_pin")
        canvas.create_polygon(x-6, y-13, x+6, y-13, x, y, fill="#bc342e", tags=tags)
        canvas.create_oval(x-7, y-23, x+7, y-9, fill="#bc342e", outline="white", tags=tags)
        canvas.create_oval(x-2, y-18, x+2, y-14, fill="white", outline="", tags=tags)

    canvas.bind("<Configure>", draw_pin, add="+")

    selected_jobsite = PROVO
    forecast_request = 0

    # Resolve typed addresses in the background so the map stays responsive.
    address_entry = ctk.CTkEntry(header, placeholder_text="Enter an address", textvariable=location)
    address_entry.grid(row=0, column=1, sticky="ew", padx=8)
    search_status = ctk.StringVar(value="")
    ctk.CTkLabel(header, textvariable=search_status).grid(row=1, column=1, sticky="w", padx=8)

    def search_address():
        query = address_entry.get().strip()
        if not query:
            search_status.set("Enter an address")
            return
        search_status.set("Searching…")

        def lookup():
            try:
                response = requests.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": query, "format": "jsonv2", "limit": 1},
                    headers={"User-Agent": "Safeweather desktop (github.com/lab-matt/Weather_app)"},
                    timeout=10,
                )
                response.raise_for_status()
                results = response.json()
                if not results:
                    raise ValueError("Address not found")
                result = results[0]
                lat, lon = float(result["lat"]), float(result["lon"])
                label = result.get("display_name", query)
            except (requests.RequestException, ValueError, KeyError) as error:
                app.after(0, lambda: search_status.set(str(error) or "Lookup failed"))
                return

            def apply_result():
                nonlocal selected_jobsite
                selected_jobsite = (lat, lon)
                jobsite_map.set_position(lat, lon)
                location.set(label)
                search_status.set("")
                load_forecast(lat, lon)
            app.after(0, apply_result)

        Thread(target=lookup, daemon=True).start()

    ctk.CTkButton(header, text="Find", command=search_address).grid(row=0, column=2, padx=4)
    address_entry.bind("<Return>", lambda _event: search_address())

    def select_location():
        nonlocal selected_jobsite
        selected_jobsite = jobsite_map.get_position()
        latitude, longitude = selected_jobsite
        location.set(f"{latitude:.5f}, {longitude:.5f}")
        load_forecast(latitude, longitude)

    ctk.CTkButton(map_area, text="Select location", command=select_location).place(
        relx=1, x=-12, y=12, anchor="ne"
    )
    credit = ctk.CTkLabel(map_area, text=LAYERS["Streets"][1], fg_color="white", text_color="black")
    credit.place(relx=1, rely=1, anchor="se")

    def switch_layer(name):
        url, attribution = LAYERS[name]
        if url != jobsite_map.tile_server:
            jobsite_map.set_tile_server(url)
            credit.configure(text=attribution)

    layers = ctk.CTkSegmentedButton(map_area, values=list(LAYERS), command=switch_layer)
    layers.set("Streets")
    layers.place(x=12, rely=1, y=-32, anchor="sw")

    forecast = resizable_pane(page.content, 205, 150)
    ctk.CTkLabel(forecast, text="Hourly forecast", font=("", 18, "bold")).pack(anchor="w", padx=8)
    info = ctk.StringVar(value="Loading forecast…")
    ctk.CTkLabel(forecast, textvariable=info).pack(anchor="w", padx=8)
    tabs = ctk.CTkFrame(forecast, fg_color="transparent")
    tabs.pack(fill="x", padx=6)
    hour_area = ScrollArea(forecast, horizontal=True)
    hour_area.pack(fill="both", expand=True)
    hazard_pane = resizable_pane(page.content, 210, 100)
    ctk.CTkLabel(hazard_pane, text="Hazards", font=("", 18, "bold")).pack(anchor="w", padx=8)
    hazard_area = ScrollArea(hazard_pane, horizontal=True)
    hazard_area.pack(fill="both", expand=True)
    hours, hazards = hour_area.content, hazard_area.content

    def scroll(event):
        if event.num in (4, 5):
            steps = -3 if event.num == 4 else 3
        elif sys.platform == "win32":
            steps = -3 if event.delta > 0 else 3
        else:
            steps = -event.delta
        if not steps:
            return
        shift_pressed = event.state & 0x0001
        widget = event.widget
        while widget is not None:
            if isinstance(widget, ScrollArea):
                if shift_pressed and widget.horizontal:
                    widget.canvas.xview_scroll(steps, "units")
                    return "break"
                if not shift_pressed:
                    start, end = widget.canvas.yview()
                    if (steps < 0 and start > 0) or (steps > 0 and end < 1):
                        widget.canvas.yview_scroll(steps, "units")
                        return "break"
            widget = widget.master
        if not shift_pressed:
            page.canvas.yview_scroll(steps, "units")
            return "break"

    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        app.bind(sequence, scroll, add="+")

    def clear(row):
        for widget in row.winfo_children():
            widget.destroy()

    def card(row, title, lines):
        frame = ctk.CTkFrame(row, corner_radius=12, border_width=1)
        frame.pack(side="left", anchor="n", padx=4, pady=4)
        ctk.CTkLabel(frame, text=title, font=("", 14, "bold")).pack(anchor="w", padx=10, pady=(4, 0))
        ctk.CTkLabel(frame, text="\n".join(lines), justify="left").pack(anchor="w", padx=10, pady=(0, 6))

    def load_forecast(lat, lon):
        nonlocal forecast_request, redraw, forecast_csv_rows
        redraw = None
        forecast_csv_rows = None
        forecast_request += 1
        request_id = forecast_request
        info.set("Loading Open-Meteo forecast…")
        for row in (tabs, hours, hazards):
            clear(row)

        def fetch():
            try:
                response = requests.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={"latitude": lat, "longitude": lon,
                            "hourly": "temperature_2m,precipitation_probability,wind_speed_10m",
                            "timezone": "auto", "forecast_days": 7},
                    timeout=15,
                )
                response.raise_for_status()
                data = response.json()
                hourly = data["hourly"]
                if not hourly.get("time"):
                    raise ValueError("Missing hourly forecast")
            except (requests.RequestException, ValueError, KeyError) as error:
                message = str(error)
                app.after(0, lambda message=message: info.set(f"Could not load forecast: {message}") if request_id == forecast_request else None)
                return

            app.after(0, lambda: display(hourly, data.get("timezone", "local time")))

        def display(hourly, timezone):
            nonlocal redraw, forecast_csv_rows
            if request_id != forecast_request:
                return
            days = {}
            for i, stamp in enumerate(hourly["time"]):
                when = datetime.fromisoformat(stamp)
                days.setdefault(when.date(), []).append((when, i))

            selected_day = next(iter(days))

            def work_readings(day):
                if work_hours is None:
                    return
                start, end = work_hours
                for when, i in days[day]:
                    if start == end or start <= when.time() <= end:
                        yield when, i

            buttons = {}
            def show_day(day):
                nonlocal selected_day
                selected_day = day
                clear(hours)
                hour_area.canvas.xview_moveto(0)
                hour_area.canvas.yview_moveto(0)
                for date, button in buttons.items():
                    button.configure(fg_color="#226b83" if date == day else "gray40")
                if work_hours is None:
                    ctk.CTkLabel(hours, text="Set valid work hours in Settings.").pack(padx=8)
                    return
                readings = list(work_readings(day))
                if not readings:
                    ctk.CTkLabel(hours, text="No readings match the work hours.").pack(padx=8)
                for when, i in readings:
                    temp, rain, wind = values(i)
                    card(hours, when.strftime("%I:%M %p").lstrip("0"), [
                        "Temp: " + ("Unavailable" if temp is None else f"{temp:.0f} °F"),
                        "Rain chance: " + ("Unavailable" if rain is None else f"{rain}%"),
                        "Wind: " + ("Unavailable" if wind is None else f"{wind} mph"),
                    ])

            def values(i):
                temp, rain, wind = (hourly[key][i] for key in (
                    "temperature_2m", "precipitation_probability", "wind_speed_10m"))
                return (None if temp is None else temp * 9 / 5 + 32, rain,
                        None if wind is None else floor(wind * 0.621371 + 0.5))

            def hazard_issues(temp, rain, wind):
                wind_limit, rain_limit, temp_limit = hazard_limits
                issues = []
                if wind_limit is not None and wind is not None and wind >= wind_limit:
                    issues.append("Crane")
                if rain_limit is not None and rain is not None and rain > rain_limit:
                    issues.append("Roofing")
                if temp_limit is not None and temp is not None and temp < temp_limit:
                    issues.append("Concrete")
                if any(limit is not None and reading is None for limit, reading
                       in zip(hazard_limits, (wind, rain, temp))):
                    issues.append("Incomplete data")
                return issues

            def csv_rows():
                enabled = "; ".join(name for name, limit in
                                    zip(("Crane", "Roofing", "Concrete"), hazard_limits)
                                    if limit is not None)
                for day in days:
                    for when, i in work_readings(day):
                        temp, rain, wind = values(i)
                        yield (when.isoformat(timespec="minutes"), timezone, lat, lon,
                               None if temp is None else round(temp, 2), rain, wind,
                               enabled, "; ".join(hazard_issues(temp, rain, wind)))

            def render_hazards():
                clear(hazards)
                if hazard_limits == (None, None, None):
                    ctk.CTkLabel(hazards, text="All hazard checks are off.").pack(padx=8)
                    return
                if work_hours is None or hazard_limits is None:
                    message = ("Set valid work hours in Settings." if work_hours is None
                               else "Set valid hazard thresholds in Settings.")
                    ctk.CTkLabel(hazards, text=message).pack(padx=8)
                    return
                for day in days:
                    lines = []
                    readings = list(work_readings(day))
                    for when, i in readings:
                        issues = hazard_issues(*values(i))
                        if issues:
                            time = when.strftime("%I:%M %p").lstrip("0")
                            lines.append(f"{time}   {', '.join(issues)}")
                    if not readings:
                        lines = ["No readings match", "the work hours"]
                    elif not lines:
                        lines = ["No hazards identified", "during work hours"]
                    card(hazards, day.strftime("%a %b %d"), lines)

            for column, day in enumerate(days):
                tabs.grid_columnconfigure(column, weight=1, uniform="day")
                button = ctk.CTkButton(tabs, text=day.strftime("%a %d"), width=1,
                                       height=26, command=lambda d=day: show_day(d))
                button.grid(row=0, column=column, sticky="ew", padx=2)
                buttons[day] = button

            def render():
                show_day(selected_day)
                render_hazards()

            info.set(f"Open-Meteo · {lat:.4f}, {lon:.4f} · {timezone} · fetched {datetime.now():%I:%M %p}")
            forecast_csv_rows = csv_rows
            redraw = render
            redraw()

        Thread(target=fetch, daemon=True).start()

    load_forecast(*PROVO)

    app.mainloop()


if __name__ == "__main__":
    main()
