#!/usr/bin/env python3
"""
pi_keypoint_receiver.py

Runs on the Raspberry Pi.
Receives desktop-estimated pose keypoints over TCP and immediately sends back
an acknowledgment that includes the Pi receive timestamp.

This is used with desktop_local_pose_benchmark.py to measure:
    frame capture on desktop -> keypoints received on Pi
"""

import argparse
import csv
import json
import os
import socket
import struct
import time
from pathlib import Path

HEADER_STRUCT = struct.Struct("!II")  # header_len, payload_len


class CsvLogger:
    def __init__(self, path: Path, header: list[str]):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.path, "w", newline="", buffering=1)
        self.writer = csv.writer(self.f)
        self.writer.writerow(header)
        self.f.flush()

    def write(self, row: list):
        self.writer.writerow(row)
        self.f.flush()

    def close(self):
        try:
            self.f.flush()
        finally:
            self.f.close()


def recv_exact(sock: socket.socket, n: int) -> bytes:
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("Socket closed while receiving data")
        data.extend(chunk)
    return bytes(data)


def send_packet(sock: socket.socket, header: dict, payload: bytes = b"") -> None:
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    sock.sendall(HEADER_STRUCT.pack(len(header_bytes), len(payload)))
    sock.sendall(header_bytes)
    if payload:
        sock.sendall(payload)


def recv_packet(sock: socket.socket) -> tuple[dict, bytes]:
    prefix = recv_exact(sock, HEADER_STRUCT.size)
    header_len, payload_len = HEADER_STRUCT.unpack(prefix)
    header = json.loads(recv_exact(sock, header_len).decode("utf-8"))
    payload = recv_exact(sock, payload_len) if payload_len else b""
    return header, payload


def handle_client(conn: socket.socket, addr, logger: CsvLogger) -> None:
    print(f"[pi-keypoint-recv] client connected: {addr}")
    try:
        while True:
            header, payload = recv_packet(conn)
            kind = header.get("kind")

            if kind == "sync_req":
                t1_pi_ns = time.time_ns()
                send_packet(
                    conn,
                    {
                        "kind": "sync_reply",
                        "seq": header["seq"],
                        "t0_desktop_ns": header["t0_desktop_ns"],
                        "t1_pi_ns": t1_pi_ns,
                        "t2_pi_ns": time.time_ns(),
                    },
                )
                continue

            if kind != "keypoints":
                raise ValueError(f"Unknown packet kind: {kind}")

            recv_ts_pi_ns = time.time_ns()
            frame_id = int(header["frame_id"])
            capture_ts_desktop_ns = int(header["capture_ts_desktop_ns"])
            est_capture_pi_ns = int(header["estimated_capture_pi_ns"])
            pose_done_ts_desktop_ns = int(header["pose_done_ts_desktop_ns"])
            est_pose_done_pi_ns = int(header["estimated_pose_done_pi_ns"])
            frame_width = int(header["frame_width"])
            frame_height = int(header["frame_height"])
            people_detected = int(header["people_detected"])
            total_keypoints_sent = int(header["total_keypoints_sent"])
            payload_bytes = len(payload)

            send_packet(
                conn,
                {
                    "kind": "keypoints_ack",
                    "frame_id": frame_id,
                    "recv_ts_pi_ns": recv_ts_pi_ns,
                    "payload_bytes": payload_bytes,
                },
            )

            parse_start_ns = time.time_ns()
            decoded = json.loads(payload.decode("utf-8")) if payload else {"keypoints": []}
            parse_done_ns = time.time_ns()

            payload_people = 0
            payload_keypoints = 0
            keypoints = decoded.get("keypoints", [])
            if isinstance(keypoints, list):
                payload_people = len(keypoints)
                for person in keypoints:
                    if isinstance(person, list):
                        payload_keypoints += len(person)

            capture_to_pi_recv_ms = (recv_ts_pi_ns - est_capture_pi_ns) / 1e6
            pose_done_to_pi_recv_ms = (recv_ts_pi_ns - est_pose_done_pi_ns) / 1e6
            parse_ms = (parse_done_ns - parse_start_ns) / 1e6

            logger.write([
                frame_id,
                capture_ts_desktop_ns,
                pose_done_ts_desktop_ns,
                est_capture_pi_ns,
                est_pose_done_pi_ns,
                recv_ts_pi_ns,
                f"{capture_to_pi_recv_ms:.3f}",
                f"{pose_done_to_pi_recv_ms:.3f}",
                f"{parse_ms:.3f}",
                payload_bytes,
                frame_width,
                frame_height,
                people_detected,
                total_keypoints_sent,
                payload_people,
                payload_keypoints,
            ])

    except KeyboardInterrupt:
        print("\n[pi-keypoint-recv] stopped by user")
    except Exception as exc:
        print(f"[pi-keypoint-recv] client ended: {exc}")
    finally:
        try:
            conn.close()
        except Exception:
            pass
        print("[pi-keypoint-recv] client disconnected")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=10001)
    ap.add_argument("--output", default=None, help="CSV output path")
    args = ap.parse_args()

    output_path = Path(args.output) if args.output else Path(
        f"pi_keypoint_receive_latency_{time.strftime('%Y%m%d_%H%M%S')}.csv"
    )

    logger = CsvLogger(
        output_path,
        [
            "frame_id",
            "capture_ts_desktop_ns",
            "pose_done_ts_desktop_ns",
            "estimated_capture_ts_pi_ns",
            "estimated_pose_done_ts_pi_ns",
            "recv_ts_pi_ns",
            "capture_to_pi_keypoints_received_ms_estimated",
            "pose_done_to_pi_keypoints_received_ms_estimated",
            "payload_parse_ms",
            "payload_bytes",
            "frame_width",
            "frame_height",
            "people_detected_header",
            "total_keypoints_sent_header",
            "people_detected_payload",
            "total_keypoints_payload",
        ],
    )

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((args.host, args.port))
    server.listen(1)

    print(f"[pi-keypoint-recv] listening on {args.host}:{args.port}")
    print(f"[pi-keypoint-recv] writing CSV to: {output_path.resolve()}")

    try:
        while True:
            conn, addr = server.accept()
            handle_client(conn, addr, logger)
    except KeyboardInterrupt:
        print("\n[pi-keypoint-recv] shutting down")
    finally:
        server.close()
        logger.close()
        print(f"[pi-keypoint-recv] saved: {output_path.resolve()}")


if __name__ == "__main__":
    main()
