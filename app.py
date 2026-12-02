import customtkinter as ctk


def main():
    app = ctk.CTk()
    app.title("Safeweather")
    app.geometry("780x680")
    app.minsize(440, 480)

    header = ctk.CTkFrame(app)
    header.pack(fill="x", padx=20, pady=16)
    header.columnconfigure(1, weight=1)
    ctk.CTkLabel(header, text="Safeweather", font=("", 24, "bold")).grid(row=0, column=0, padx=14, pady=10)
    ctk.CTkLabel(header, text="Provo, UT 84606").grid(row=0, column=1)
    ctk.CTkButton(header, text="Settings", width=85, state="disabled").grid(row=0, column=2, padx=14)

    map_area = ctk.CTkFrame(app)
    map_area.pack(fill="both", expand=True, padx=20)
    ctk.CTkLabel(map_area, text="Jobsite map").place(relx=0.5, rely=0.5, anchor="center")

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
