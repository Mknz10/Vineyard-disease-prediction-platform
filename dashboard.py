import time
import httpx
import pandas as pd
import streamlit as st

BACKEND_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="IoT Slope Monitor - CP04", layout="wide")
st.title("Monitorizare Timeseries & Detecție Anomalii (Edge vs. Cloud)")

placeholder = st.empty()

while True:
    try:
        stats = httpx.get(f"{BACKEND_BASE}/stats", timeout=3.0).json()
        records = httpx.get(f"{BACKEND_BASE}/telemetry?limit=250", timeout=3.0).json()
        anomalies = httpx.get(f"{BACKEND_BASE}/anomalies", timeout=3.0).json()
    except Exception as e:
        placeholder.error(f"Nu mă pot conecta la Backend ({BACKEND_BASE}): {e}")
        time.sleep(2)
        continue

    with placeholder.container():
        # 1. Metrici generale + Rezumat Anomalii Edge & Cloud
        drifted = [
            d["node_id"]
            for d in anomalies["cloud_drift"]
            if d["cloud_status"] == "DRIFT_DETECTED"
        ]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total pachete stocate", stats["total_packets"])
        c2.metric("Edge: Spikes detectate", anomalies["edge_summary"]["spikes_detected"])
        c3.metric("Edge: Pachete lipsă", anomalies["edge_summary"]["missing_packets"])
        c4.metric(
            "Cloud: Stații cu Drift",
            len(drifted),
            delta=", ".join(drifted) if drifted else "Normal",
            delta_color="inverse",
        )

        # 2. Grafic Timeseries Temperatura Aerului (evidențiază Spike-ul și Drift-ul)
        if records:
            df = pd.DataFrame(records)
            df["received_at"] = pd.to_datetime(df["received_at"])
            df = df.sort_values("received_at")
            df["time_sec"] = df["received_at"].dt.floor("s")

            st.subheader("Serie Temporală: Temperatura Aerului (Spikes pe mid_03 & Drift pe crest_05)")
            pivot_temp = df.pivot_table(
                index="time_sec", columns="node_id", values="air_temperature", aggfunc="mean"
            )
            st.line_chart(pivot_temp)

        # 3. Tabele de analiză Cloud Drift și Evenimente Edge
        col_left, col_right = st.columns(2)

        with col_left:
            st.subheader("Analiză Cloud: Trend & Sensor Drift")
            if anomalies["cloud_drift"]:
                st.dataframe(pd.DataFrame(anomalies["cloud_drift"]), use_container_width=True)
            else:
                st.info("Se colectează minimum 12 eșantioane per stație pentru analiza de drift...")

        with col_right:
            st.subheader("Ultimele Anomalii Edge (Spikes & Date Lipsă)")
            if anomalies["recent_edge_events"]:
                st.dataframe(pd.DataFrame(anomalies["recent_edge_events"]), use_container_width=True)
            else:
                st.info("Nicio anomalie Edge înregistrată încă.")

    time.sleep(2)