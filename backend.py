import sqlite3
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

DB_FILE = "telemetry.db"
app = FastAPI(title="IoT Slope Monitoring Backend", version="1.0")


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
                moisture_60cm REAL NOT NULL
            )
        """)
        conn.commit()


@app.on_event("startup")
def on_startup():
    init_db()
    print(f"[BACKEND] Baza de date '{DB_FILE}' este pregătită.")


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
                moisture_5cm, moisture_25cm, moisture_60cm
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            ),
        )
        conn.commit()
        record_id = cursor.lastrowid

    print(
        f"[BACKEND-DB] Salvat #{record_id} | {packet.node_id} (Y={packet.position_y}m) | "
        f"Soil 60cm: {packet.soil_moisture.depth_60cm}%"
    )
    return {"status": "stored", "id": record_id, "received_at": received_at}


# --- Endpoint GET: ultimele N înregistrări (cu filtru opțional pe stație) ---
@app.get("/telemetry")
def get_telemetry(
    limit: int = Query(50, ge=1, le=1000),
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