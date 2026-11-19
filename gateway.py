import asyncio
import json
from datetime import datetime
import httpx

HOST = "127.0.0.1"
PORT = 8888
BACKEND_URL = "http://127.0.0.1:8000/telemetry"

# Coadă asincronă între recepția TCP și trimiterea HTTP către Backend
packet_queue: asyncio.Queue = asyncio.Queue(maxsize=1000)

# Contoare pentru statistici
total_packets_received = 0
total_packets_forwarded = 0
total_forward_errors = 0
start_time = None


async def handle_sensor_node(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    """Tratează conexiunea TCP asincronă cu o stație senzor."""
    global total_packets_received

    while True:
        line = await reader.readline()
        if not line:
            break

        try:
            data = json.loads(line.decode("utf-8").strip())
            total_packets_received += 1

            # 1. Pune pachetul în coadă pentru a fi trimis către Backend (non-blocant)
            try:
                packet_queue.put_nowait(data)
            except asyncio.QueueFull:
                print("[WARN] Coada către Backend este plină! Pachet pierdut.")

            # 2. Log recepție TCP
            now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            soil = data["soil_moisture"]
            print(
                f"[{now}] [GATEWAY-RX] Node: {data['node_id']} (Y={data['position_y']:>4.1f}m) | "
                f"Air: {data['air_temperature']:>4.1f}°C | "
                f"Soil: [5cm:{soil['depth_5cm']:>4.1f}%, 25cm:{soil['depth_25cm']:>4.1f}%, 60cm:{soil['depth_60cm']:>4.1f}%]"
            )

            # 3. Trimite ACK imediat către senzor
            response = {"status": "ACK", "node_id": data["node_id"]}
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
    """Afișează periodic statisticile Gateway-ului."""
    while True:
        await asyncio.sleep(5)
        elapsed = (datetime.now() - start_time).total_seconds()
        rate = total_packets_received / elapsed if elapsed > 0 else 0
        print(
            f"\n--- [GATEWAY STATS] RX: {total_packets_received} | "
            f"TX Backend: {total_packets_forwarded} | Erori TX: {total_forward_errors} | "
            f"Coadă: {packet_queue.qsize()} | Rata: {rate:.2f} pkt/s ---\n"
        )


async def main():
    global start_time
    start_time = datetime.now()
    server = await asyncio.start_server(handle_sensor_node, HOST, PORT)
    addr = server.sockets[0].getsockname()

    print("============================================================")
    print(f"[GATEWAY] Pornit pe {addr[0]}:{addr[1]} (Event Loop: asyncio)")
    print(f"[GATEWAY] Forward HTTP POST către: {BACKEND_URL}")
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