import asyncio
import json
import time
from collections import defaultdict, deque
from datetime import datetime
import httpx

HOST = "127.0.0.1"
PORT = 8888
BACKEND_URL = "http://127.0.0.1:8000/telemetry"

# Coadă asincronă între recepția TCP și trimiterea HTTP către Backend
packet_queue: asyncio.Queue = asyncio.Queue(maxsize=1000)

# Memorie Edge per stație pentru detecție în timp real
temp_history = defaultdict(lambda: deque(maxlen=5))
last_seen_ts = {}

# Contoare pentru statistici
total_packets_received = 0
total_packets_forwarded = 0
total_forward_errors = 0
total_spikes_detected = 0
total_missing_packets = 0
start_time = None


async def handle_sensor_node(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    """Tratează conexiunea TCP asincronă și detectează anomalii la nivel Edge."""
    global total_packets_received, total_spikes_detected, total_missing_packets

    while True:
        line = await reader.readline()
        if not line:
            break

        try:
            data = json.loads(line.decode("utf-8").strip())
            node = data["node_id"]
            now_ts = time.time()
            total_packets_received += 1

            # --- 1. EDGE DETECTION: DATE LIPSĂ (Gap > 2.5s față de intervalul de 1s) ---
            missing_count = 0
            if node in last_seen_ts:
                gap = now_ts - last_seen_ts[node]
                if gap > 2.5:
                    missing_count = int(round(gap)) - 1
                    total_missing_packets += missing_count
                    print(
                        f"[EDGE-ANOMALY] DATE LIPSĂ pe {node}: decalaj {gap:.1f}s "
                        f"(~{missing_count} pachete pierdute)"
                    )
            last_seen_ts[node] = now_ts

            # --- 2. EDGE DETECTION: SPIKE (Deviație bruscă > 6°C față de media locală) ---
            air_temp = data["air_temperature"]
            is_spike = False
            if len(temp_history[node]) >= 3:
                local_mean = sum(temp_history[node]) / len(temp_history[node])
                if abs(air_temp - local_mean) > 6.0:
                    is_spike = True
                    total_spikes_detected += 1
                    print(
                        f"[EDGE-ANOMALY] SPIKE pe {node}: Air={air_temp:.1f}°C "
                        f"(Media ferestrei: {local_mean:.1f}°C)"
                    )

            # Actualizăm fereastra glisantă doar cu valori normale (evităm poluarea mediei)
            if not is_spike:
                temp_history[node].append(air_temp)

            # Îmbogățim pachetul cu eticheta anomaliei Edge
            if is_spike:
                data["edge_anomaly"] = "SPIKE"
            elif missing_count > 0:
                data["edge_anomaly"] = "MISSING_DATA"
            else:
                data["edge_anomaly"] = "OK"
            data["missing_count"] = missing_count

            # 3. Pune pachetul în coadă pentru a fi trimis către Backend (non-blocant)
            try:
                packet_queue.put_nowait(data)
            except asyncio.QueueFull:
                print("[WARN] Coada către Backend este plină! Pachet pierdut.")

            # 4. Log recepție TCP
            now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            soil = data["soil_moisture"]
            tag = f" [!{data['edge_anomaly']}]" if data["edge_anomaly"] != "OK" else ""
            print(
                f"[{now}] [GATEWAY-RX] Node: {node} (Y={data['position_y']:>4.1f}m) | "
                f"Air: {air_temp:>4.1f}°C | "
                f"Soil: [5cm:{soil['depth_5cm']:>4.1f}%, 25cm:{soil['depth_25cm']:>4.1f}%, 60cm:{soil['depth_60cm']:>4.1f}%]{tag}"
            )

            # 5. Trimite ACK imediat către senzor
            response = {"status": "ACK", "node_id": node}
            writer.write((json.dumps(response) + "\n").encode("utf-8"))
            await writer.drain()

        except json.JSONDecodeError:
            continue
        except Exception as e:
            print(f"[ERR] Eroare la procesarea pachetului TCP: {e}")
            break

    writer.close()
    await writer.wait_closed()


async def backend_forwarder():
    """Worker asincron care scoate pachetele din coadă și le trimite prin HTTP POST la Backend."""
    global total_packets_forwarded, total_forward_errors

    async with httpx.AsyncClient(timeout=5.0) as client:
        while True:
            packet = await packet_queue.get()
            try:
                resp = await client.post(BACKEND_URL, json=packet)
                if resp.status_code == 200:
                    total_packets_forwarded += 1
                else:
                    total_forward_errors += 1
                    print(f"[GATEWAY-TX ERR] Backend status {resp.status_code}: {resp.text}")
            except httpx.RequestError as e:
                total_forward_errors += 1
                print(f"[GATEWAY-TX ERR] Backend indisponibil ({e})")
            finally:
                packet_queue.task_done()


async def stats_monitor():
    """Afișează periodic statisticile Gateway-ului și ale anomaliilor Edge."""
    while True:
        await asyncio.sleep(5)
        elapsed = (datetime.now() - start_time).total_seconds()
        rate = total_packets_received / elapsed if elapsed > 0 else 0
        print(
            f"\n--- [GATEWAY-EDGE STATS] RX: {total_packets_received} | "
            f"TX: {total_packets_forwarded} | Spikes: {total_spikes_detected} | "
            f"Date Lipsă: {total_missing_packets} | Coadă: {packet_queue.qsize()} | Rata: {rate:.2f} pkt/s ---\n"
        )


async def main():
    global start_time
    start_time = datetime.now()
    server = await asyncio.start_server(handle_sensor_node, HOST, PORT)
    addr = server.sockets[0].getsockname()

    print("============================================================")
    print(f"[GATEWAY-EDGE] Pornit pe {addr[0]}:{addr[1]} (Event Loop: asyncio)")
    print(f"[GATEWAY-EDGE] Forward HTTP POST către: {BACKEND_URL}")
    print("============================================================\n")

    async with server:
        await asyncio.gather(
            server.serve_forever(),
            backend_forwarder(),
            stats_monitor(),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[GATEWAY] Oprire la cererea utilizatorului.")