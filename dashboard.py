import time
import httpx
import pandas as pd
import streamlit as st

BACKEND_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="IoT Slope Monitor", layout="wide")
st.title("Monitorizare Microclimat & Umiditate Sol (Pantă 30°)")

placeholder = st.empty()

while True:
    try:
        stats = httpx.get(f"{BACKEND_BASE}/stats", timeout=3.0).json()
        records = httpx.get(f"{BACKEND_BASE}/telemetry?limit=150", timeout=3.0).json()
    except Exception as e:
        placeholder.error(f"Nu mă pot conecta la Backend ({BACKEND_BASE}): {e}")
        time.sleep(2)
        continue

    with placeholder.container():
        # 1. Metrici generale
        c1, c2 = st.columns(2)
        c1.metric("Total pachete stocate", stats["total_packets"])
        c2.metric("Stații active", stats["active_stations"])

        # 2. Ultimele valori per stație (carduri)
        if stats["latest_by_station"]:
            st.subheader("Status stații pe pantă (0m = Vale, 100m = Creastă)")
            cols = st.columns(len(stats["latest_by_station"]))
            for col, st_data in zip(cols, stats["latest_by_station"]):
                col.metric(
                    label=f"{st_data['node_id']} (Y={st_data['position_y']}m)",
                    value=f"{st_data['moisture_60cm']}% (60cm)",
                    delta=f"5cm: {st_data['moisture_5cm']}% | {st_data['air_temperature']}°C",
                )

        # 3. Grafice live
        if records:
            df = pd.DataFrame(records)
            df["received_at"] = pd.to_datetime(df["received_at"])
            df = df.sort_values("received_at")

            col_left, col_right = st.columns(2)

            with col_left:
                st.subheader("Evoluție umiditate 60 cm (toate stațiile)")
                df["time_sec"] = df["received_at"].dt.floor("s")
                pivot = df.pivot_table(
                    index="time_sec", columns="node_id", values="moisture_60cm", aggfunc="mean"
                ).ffill()
                st.line_chart(pivot)

            with col_right:
                st.subheader("Profilul umidității de-a lungul pantei (ultimele citiri)")
                latest_df = (
                    pd.DataFrame(stats["latest_by_station"])
                    .set_index("position_y")[["moisture_5cm", "moisture_25cm", "moisture_60cm"]]
                )
                st.line_chart(latest_df)

    time.sleep(2)