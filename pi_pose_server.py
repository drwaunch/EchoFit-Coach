#!/usr/bin/env python3
"""
pi_pose_server.py

Runs on the Raspberry Pi.
Receives JPEG frames from the desktop over TCP, runs YOLOv8n-pose,
and logs latency data while the program is running.

This server supports a small clock-offset handshake so the Pi can estimate:
    desktop frame capture time expressed in the Pi clock domain

That lets the CSV include an end-to-end latency estimate even when the
Desktop and Pi clocks are not perfectly synchronized.
"""

import argparse
import csv
import json
import os
import socket
import struct
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import cv2
cv2.setNumThreads(0)
import numpy as np
from ultralytics import YOLO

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
    header_bytes = json.dumps(header).encode("utf-8")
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



def count_people(result) -> int:
    kps = getattr(result, "keypoints", None)
    if kps is None:
        return 0
    try:
        return len(kps)
    except Exception:
        return 0



def decode_jpeg(payload: bytes):
    arr = np.frombuffer(payload, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)



def handle_client(conn: socket.socket, addr, model, logger, view: bool) -> None:
    print(f"[pi-server] client connected: {addr}")
    try:
        while True:
            header, payload = recv_packet(conn)
            kind = header.get("kind")

            if kind == "sync_req":
                t1_pi_ns = time.time_ns()
                reply = {
                    "kind": "sync_reply",
                    "seq": header["seq"],
                    "t0_desktop_ns": header["t0_desktop_ns"],
                    "t1_pi_ns": t1_pi_ns,
                    "t2_pi_ns": time.time_ns(),
                }
                send_packet(conn, reply)
                continue

            if kind != "frame":
                raise ValueError(f"Unknown packet kind: {kind}")

            frame_id = int(header["frame_id"])
            capture_ts_desktop_ns = int(header["capture_ts_desktop_ns"])
            est_capture_pi_ns = int(header["estimated_capture_pi_ns"])
            jpeg_bytes = len(payload)

            recv_ts_pi_ns = time.time_ns()
            decode_start_pi_ns = recv_ts_pi_ns
            frame = decode_jpeg(payload)
            decode_done_pi_ns = time.time_ns()
            if frame is None:
                raise RuntimeError("Failed to decode JPEG frame")

            infer_start_pi_ns = time.time_ns()
            results = model(frame, verbose=False)
            pose_done_pi_ns = time.time_ns()

            result0 = results[0] if results else None
            people = count_people(result0)
            h, w = frame.shape[:2]

            capture_to_pose_ms = (pose_done_pi_ns - est_capture_pi_ns) / 1e6
            recv_to_pose_ms = (pose_done_pi_ns - recv_ts_pi_ns) / 1e6
            decode_ms = (decode_done_pi_ns - decode_start_pi_ns) / 1e6
            inference_only_ms = (pose_done_pi_ns - infer_start_pi_ns) / 1e6

            logger.write([
                frame_id,
                capture_ts_desktop_ns,
                est_capture_pi_ns,
                recv_ts_pi_ns,
                decode_done_pi_ns,
                infer_start_pi_ns,
                pose_done_pi_ns,
                f"{capture_to_pose_ms:.3f}",
                f"{recv_to_pose_ms:.3f}",
                f"{decode_ms:.3f}",
                f"{inference_only_ms:.3f}",
                jpeg_bytes,
                w,
                h,
                people,
            ])

            reply = {
                "kind": "frame_result",
                "frame_id": frame_id,
                "pose_done_pi_ns": pose_done_pi_ns,
                "capture_to_pose_ms": capture_to_pose_ms,
                "recv_to_pose_ms": recv_to_pose_ms,
                "decode_ms": decode_ms,
                "inference_only_ms": inference_only_ms,
                "people_detected": people,
            }
            send_packet(conn, reply)

            if view:
                shown = frame.copy()
                text = f"frame={frame_id} e2e={capture_to_pose_ms:.1f} ms infer={inference_only_ms:.1f} ms"
                cv2.putText(shown, text, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
                cv2.imshow("Pi Pose Server", shown)
                cv2.waitKey(1)

    except KeyboardInterrupt:
        print("\n[pi-server] stopped by user")
    except Exception as exc:
        print(f"[pi-server] client ended: {exc}")
    finally:
        try:
            conn.close()
        except Exception:
            pass
        cv2.destroyAllWindows()
        print("[pi-server] client disconnected")



def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=9999)
    ap.add_argument("--model", default="yolov8n-pose.pt")
    ap.add_argument("--output", default=None, help="CSV output path")
    ap.add_argument("--view", action="store_true")
    args = ap.parse_args()

    output_path = Path(args.output) if args.output else Path(
        f"pi_pose_latency_{time.strftime('%Y%m%d_%H%M%S')}.csv"
    )
    logger = CsvLogger(
        output_path,
        [
            "frame_id",
            "capture_ts_desktop_ns",
            "estimated_capture_ts_pi_ns",
            "recv_ts_pi_ns",
            "decode_done_ts_pi_ns",
            "infer_start_ts_pi_ns",
            "pose_done_ts_pi_ns",
            "capture_to_pose_ms_estimated",
            "recv_to_pose_ms",
            "decode_ms",
            "inference_only_ms",
            "jpeg_bytes",
            "frame_width",
            "frame_height",
            "people_detected",
        ],
    )

    print(f"[pi-server] loading model: {args.model}")
    model = YOLO(args.model)
    print("[pi-server] model ready")

    # Warm up model with a blank frame so first logged sample is less skewed.
    blank = np.zeros((640, 640, 3), dtype=np.uint8)
    _ = model(blank, verbose=False)

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((args.host, args.port))
    server.listen(1)

    print(f"[pi-server] listening on {args.host}:{args.port}")
    print(f"[pi-server] writing CSV to: {output_path.resolve()}")

    try:
        while True:
            conn, addr = server.accept()
            handle_client(conn, addr, model, logger, args.view)
    except KeyboardInterrupt:
        print("\n[pi-server] shutting down")
    finally:
        server.close()
        logger.close()
        cv2.destroyAllWindows()
        print(f"[pi-server] saved: {output_path.resolve()}")


if __name__ == "__main__":
    main()
