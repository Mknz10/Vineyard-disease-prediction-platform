import sqlite3
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

DB_FILE = "telemetry.db"
app = FastAPI(title="IoT Slope Monitoring Backend - CP04", version="2.0")


# --- Modele Pydantic pentru validarea JSON-ului primit de la Gateway ---
class SoilMoisture(BaseModel):
    depth_5cm: float = Field(..., ge=0.0, le=100.0)
    depth_25cm: float = Field(..., ge=0.0, le=100.0)
    depth_60cm: float = Field(..., ge=0.0, le=100.0)


class TelemetryPacket(BaseModel):
    node_id: str
    position_y: float
    elevation: float
    air_temperature: float
    air_humidity: float
    solar_radiation: float
    rain_mm: float
    soil_moisture: SoilMoisture
    edge_anomaly: Optional[str] = "OK"
    missing_count: Optional[int] = 0


# --- Inițializare bază de date SQLite ---
def init_db():
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                received_at TEXT NOT NULL,
                node_id TEXT NOT NULL,
                position_y REAL NOT NULL,
                elevation REAL NOT NULL,
                air_temperature REAL NOT NULL,
                air_humidity REAL NOT NULL,
                solar_radiation REAL NOT NULL,
                rain_mm REAL NOT NULL,
                moisture_5cm REAL NOT NULL,
                moisture_25cm REAL NOT NULL,
                moisture_60cm REAL NOT NULL,
                edge_anomaly TEXT NOT NULL DEFAULT 'OK',
                missing_count INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.commit()


@app.on_event("startup")
def on_startup():
    init_db()
    print(f"[BACKEND] Baza de date '{DB_FILE}' (schema CP04) este pregătită.")


# --- Endpoint POST: recepție și stocare pachete ---
@app.post("/telemetry")
def receive_telemetry(packet: TelemetryPacket):
    received_at = datetime.now().isoformat()

    with sqlite3.connect(DB_FILE) as conn:
        cursor = conn.execute(
            """
            INSERT INTO telemetry (
                received_at, node_id, position_y, elevation,
                air_temperature, air_humidity, solar_radiation, rain_mm,
                moisture_5cm, moisture_25cm, moisture_60cm,
                edge_anomaly, missing_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                received_at,
                packet.node_id,
                packet.position_y,
                packet.elevation,
                packet.air_temperature,
                packet.air_humidity,
                packet.solar_radiation,
                packet.rain_mm,
                packet.soil_moisture.depth_5cm,
                packet.soil_moisture.depth_25cm,
                packet.soil_moisture.depth_60cm,
                packet.edge_anomaly,
                packet.missing_count,
            ),
        )
        conn.commit()
        record_id = cursor.lastrowid

    if packet.edge_anomaly != "OK":
        print(
            f"[BACKEND-ANOMALY] Salvat #{record_id} | {packet.node_id} | "
            f"Tip: {packet.edge_anomaly} (Missing={packet.missing_count}) | Air={packet.air_temperature}°C"
        )
    else:
        print(
            f"[BACKEND-DB] Salvat #{record_id} | {packet.node_id} (Y={packet.position_y}m) | "
            f"Air: {packet.air_temperature}°C"
        )
    return {"status": "stored", "id": record_id, "received_at": received_at}


# --- Endpoint GET: ultimele N înregistrări ---
@app.get("/telemetry")
def get_telemetry(
    limit: int = Query(150, ge=1, le=2000),
    node_id: Optional[str] = None,
):
    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        if node_id:
            rows = conn.execute(
                "SELECT * FROM telemetry WHERE node_id = ? ORDER BY id DESC LIMIT ?",
                (node_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM telemetry ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    return [dict(row) for row in rows]


# --- Endpoint GET: statistici și ultima citire per stație ---
@app.get("/stats")
def get_stats():
    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute("SELECT COUNT(*) as total FROM telemetry").fetchone()["total"]
        latest_per_node = conn.execute(
            """
            SELECT t.*
            FROM telemetry t
            INNER JOIN (
                SELECT node_id, MAX(id) AS max_id
                FROM telemetry
                GROUP BY node_id
            ) latest ON t.id = latest.max_id
            ORDER BY t.position_y ASC
            """
        ).fetchall()

    return {
        "total_packets": total,
        "active_stations": len(latest_per_node),
        "latest_by_station": [dict(row) for row in latest_per_node],
    }


# --- Endpoint GET: Analiză Cloud pe Serii Temporale (Trend / Sensor Drift) ---
@app.get("/anomalies")
def get_anomalies():
    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row

        total_spikes = conn.execute(
            "SELECT COUNT(*) as c FROM telemetry WHERE edge_anomaly = 'SPIKE'"
        ).fetchone()["c"]
        total_missing = conn.execute(
            "SELECT COALESCE(SUM(missing_count), 0) as c FROM telemetry"
        ).fetchone()["c"]

        # Ultimele evenimente Edge detectate
        recent_edge_events = conn.execute(
            """
            SELECT id, received_at, node_id, air_temperature, edge_anomaly, missing_count
            FROM telemetry
            WHERE edge_anomaly != 'OK'
            ORDER BY id DESC LIMIT 10
            """
        ).fetchall()

        # Analiză Cloud Drift per stație (comparație fereastră inițială vs fereastră recentă)
        stations = conn.execute(
            "SELECT DISTINCT node_id, position_y FROM telemetry ORDER BY position_y ASC"
        ).fetchall()

        drift_analysis = []
        for st in stations:
            node = st["node_id"]
            # Excludem spike-urile punctuale ca să izolăm trendul lent (drift)
            rows = conn.execute(
                """
                SELECT air_temperature FROM telemetry
                WHERE node_id = ? AND edge_anomaly != 'SPIKE'
                ORDER BY id ASC
                """,
                (node,),
            ).fetchall()

            temps = [r["air_temperature"] for r in rows]
            if len(temps) >= 12:
                baseline_mean = sum(temps[:5]) / 5.0
                recent_mean = sum(temps[-5:]) / 5.0
                drift_delta = round(recent_mean - baseline_mean, 2)
                is_drift = drift_delta > 4.0  # Prag de drift pozitiv anormal
                drift_analysis.append({
                    "node_id": node,
                    "position_y": st["position_y"],
                    "baseline_temp_c": round(baseline_mean, 2),
                    "recent_temp_c": round(recent_mean, 2),
                    "drift_delta_c": drift_delta,
                    "cloud_status": "DRIFT_DETECTED" if is_drift else "NORMAL",
                })

    return {
        "edge_summary": {
            "spikes_detected": total_spikes,
            "missing_packets": total_missing,
        },
        "cloud_drift": drift_analysis,
        "recent_edge_events": [dict(r) for r in recent_edge_events],
    }