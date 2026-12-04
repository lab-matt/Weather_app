from io import BytesIO
from threading import local
from threading import Thread
from time import monotonic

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
    ctk.CTkButton(header, text="Settings", width=85, state="disabled").grid(row=0, column=3, padx=14)

    map_area = ctk.CTkFrame(app)
    map_area.pack(fill="both", expand=True, padx=20)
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
            app.after(0, apply_result)

        Thread(target=lookup, daemon=True).start()

    ctk.CTkButton(header, text="Find", command=search_address).grid(row=0, column=2, padx=4)
    address_entry.bind("<Return>", lambda _event: search_address())

    def select_location():
        nonlocal selected_jobsite
        selected_jobsite = jobsite_map.get_position()
        latitude, longitude = selected_jobsite
        location.set(f"{latitude:.5f}, {longitude:.5f}")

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

    for title, placeholder in [
        ("Hourly forecast", "Forecast dates and hours will appear here."),
        ("Hazards", "Hourly activity summaries will appear here."),
    ]:
        section = ctk.CTkFrame(app)
        section.pack(fill="x", padx=20, pady=(12, 6))
        ctk.CTkLabel(section, text=title, font=("", 18, "bold")).pack(anchor="w", padx=16, pady=(8, 0))
        ctk.CTkLabel(section, text=placeholder).pack(anchor="w", padx=16, pady=(0, 10))

    app.mainloop()


if __name__ == "__main__":
    main()
