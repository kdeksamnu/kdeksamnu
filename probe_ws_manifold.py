#!/usr/bin/env python3
"""
[Σ-7] 1-Second Live WebSocket Cadence & FDE9 Transition Logger for /ws/manifold
Captures ws://127.0.0.1:8765/ws/manifold, records every FDE9 state transition
(0x01 <-> 0x07), and verifies AUD-010 clamps (phi_red <= 0.02, label <= 30 chars).
"""

import asyncio
import base64
import json
import os
import socket
import struct
import time

WS_HOST = "127.0.0.1"
WS_PORT = 8765
WS_PATH = "/ws/manifold"
DURATION_SEC = 1.0


def _stdlib_ws_probe(duration_sec: float = 1.0) -> list[tuple[float, dict]]:
    """Zero-dependency RFC 6455 WebSocket client fallback."""
    sock = socket.create_connection((WS_HOST, WS_PORT), timeout=5.0)
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    handshake = (
        f"GET {WS_PATH} HTTP/1.1\r\n"
        f"Host: {WS_HOST}:{WS_PORT}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    ).encode("ascii")
    sock.sendall(handshake)

    resp = b""
    while b"\r\n\r\n" not in resp:
        chunk = sock.recv(1024)
        if not chunk:
            raise RuntimeError("Socket closed during WebSocket handshake.")
        resp += chunk

    if b"101 Switching Protocols" not in resp:
        raise RuntimeError(f"Unexpected handshake response: {resp.splitlines()[0]!r}")

    events: list[tuple[float, dict]] = []
    t_start = time.perf_counter()

    def recv_exact(n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            part = sock.recv(n - len(buf))
            if not part:
                raise EOFError("Connection closed")
            buf.extend(part)
        return bytes(buf)

    try:
        while (time.perf_counter() - t_start) < duration_sec:
            hdr = recv_exact(2)
            opcode = hdr[0] & 0x0F
            length = hdr[1] & 0x7F
            if length == 126:
                length = struct.unpack(">H", recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", recv_exact(8))[0]
            payload = recv_exact(length)
            if opcode == 0x01:
                dt_ms = (time.perf_counter() - t_start) * 1000.0
                events.append((dt_ms, json.loads(payload.decode("utf-8"))))
            elif opcode == 0x08:
                break
    finally:
        sock.close()
    return events


async def _websockets_probe(duration_sec: float = 1.0) -> list[tuple[float, dict]]:
    import websockets

    uri = f"ws://{WS_HOST}:{WS_PORT}{WS_PATH}"
    events: list[tuple[float, dict]] = []
    async with websockets.connect(uri, open_timeout=5.0) as ws:
        t_start = time.perf_counter()
        while (time.perf_counter() - t_start) < duration_sec:
            raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
            dt_ms = (time.perf_counter() - t_start) * 1000.0
            events.append((dt_ms, json.loads(raw)))
    return events


def main():
    t0 = time.perf_counter()
    try:
        events = asyncio.run(_websockets_probe(DURATION_SEC))
        client_mode = "websockets"
    except ImportError:
        events = _stdlib_ws_probe(DURATION_SEC)
        client_mode = "stdlib_rfc6455"

    elapsed = time.perf_counter() - t0
    measured_hz = len(events) / elapsed if elapsed > 0 else 0.0

    print(f"=== /ws/manifold 1-SECOND TELEMETRY & TRANSITION LOG ({client_mode}) ===")
    print(f"Frames Captured : {len(events)} in {elapsed:.4f}s")
    print(f"Measured Rate   : {measured_hz:.2f} Hz (Target Carrier: 84.00 Hz)")

    # Detect and log every FDE9 state transition across the window
    transitions = []
    prev_state = None
    for dt_ms, frame in events:
        cur_state = str(frame.get("fde9_state", "0x01"))[:4]
        if prev_state is None:
            transitions.append((dt_ms, "INIT", cur_state, frame))
        elif cur_state != prev_state:
            transitions.append((dt_ms, prev_state, cur_state, frame))
        prev_state = cur_state

    print(f"\n=== FDE9 STATE TRANSITIONS ({len(transitions)} events) ===")
    for dt_ms, old_s, new_s, f in transitions:
        seq = f.get("seq", "-")
        w_idx = f.get("write_idx", "-")
        dphi = f.get("dPhi_dt", 0.0)
        lbl = f.get("label", "")
        print(
            f"  +{dt_ms:6.1f} ms | {old_s:<4} -> {new_s:<4} | "
            f"seq={str(seq):<4} w_idx={str(w_idx):<4} | dPhi/dt={dphi:.3f} | {lbl}"
        )

    if events:
        _, latest = events[-1]
        phi_red = float(latest.get("phi_red", 0.0))
        label = str(latest.get("label", ""))
        print(f"\n[AUD-010 Guard] phi_red <= 0.02 : {phi_red <= 0.02} ({phi_red})")
        print(f"[AUD-010 Guard] len(label) <= 30: {len(label) <= 30} ({len(label)} chars)")


if __name__ == "__main__":
    main()
