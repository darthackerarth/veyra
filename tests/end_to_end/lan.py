#!/usr/bin/env python3
"""Exercise the compiled receiver over real TCP/TLS, including a resumed upload."""
import argparse
import hashlib
import json
from pathlib import Path
import socket
import ssl
import struct
import subprocess
import tempfile
import time
import threading


def frame(channel, kind, payload=b"", **fields):
    data = json.dumps({"type": kind, **fields}).encode()
    channel.sendall(struct.pack(">I", len(data)) + data + payload)
    size = struct.unpack(">I", read(channel, 4))[0]
    if not 1 <= size <= 16_384:
        raise RuntimeError("Invalid response length")
    return json.loads(read(channel, size))


def read(channel, size):
    buffer = bytearray()
    while len(buffer) < size:
        chunk = channel.recv(size - len(buffer))
        if not chunk:
            raise EOFError("Veyra disconnected")
        buffer.extend(chunk)
    return bytes(buffer)


def connect(port, fingerprint, *, delay_hello=False):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    raw = socket.create_connection(("127.0.0.1", port), timeout=20)
    if delay_hello:
        # Let accept finish before ClientHello to exercise Windows socket inheritance.
        time.sleep(0.15)
    channel = context.wrap_socket(raw, server_hostname="localhost")
    try:
        if hashlib.sha256(channel.getpeercert(binary_form=True)).hexdigest() != fingerprint:
            raise RuntimeError("Incorrect receiver certificate")
        if frame(channel, "HELLO", version=1) != {"type": "HELLO", "version": 1}:
            raise RuntimeError("Unsupported version")
        return channel
    except Exception:
        channel.close()
        raise


def benchmark_urls(port, fingerprint, auth):
    samples = []
    for n in range(100):
        start = time.perf_counter_ns()
        with connect(port, fingerprint) as channel:
            auth(channel)
            ready = time.perf_counter_ns()
            receipt = frame(channel, "MEDIA_OFFER", id=f"{n+1:032x}", media={
                "kind": "url", "url": "https://example.com/benchmark"
            })
            end = time.perf_counter_ns()
            assert receipt["type"] == "TRANSFER_COMPLETE"
            samples.append((end - start, end - ready))
    for label, series in zip(("fresh TLS", "authenticated"), zip(*samples)):
        ordered = sorted(series)
        values = " ".join(f"p{q}={ordered[q-1] / 1e6:.2f}ms" for q in (50, 95, 99))
        print(f"URL loopback {label} to receipt (n=100): {values}")


def exercise(core, mib, benchmark):
    try:
        with socket.socket():
            pass
    except PermissionError:
        print("SKIP: this environment blocks TCP sockets")
        return 77

    with tempfile.TemporaryDirectory(prefix="veyra-lan-") as folder:
        state = Path(folder) / "state"
        inbox = Path(folder) / "inbox"
        with subprocess.Popen([core, state, inbox, "127.0.0.1:0", str(max(mib, 2))],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            try:
                ready = json.loads(proc.stdout.readline())
                assert ready["type"] == "ready"
                port = int(ready["address"].rsplit(":", 1)[1])
                fingerprint = ready["fingerprint"]
                proc.stdin.write('{"type":"invite"}\n')
                proc.stdin.flush()
                invite = json.loads(proc.stdout.readline())
                assert invite["type"] == "invite"
                events = []

                def collect_events():
                    for line in proc.stdout:
                        event = json.loads(line)
                        if event["type"] in {"url", "file"}:
                            events.append(event)
                        if event["type"] == "url":
                            proc.stdin.write(json.dumps({
                                "type": "open_result", "id": event["id"], "status": "skipped",
                            }) + "\n")
                            proc.stdin.flush()

                reader = threading.Thread(target=collect_events, daemon=True)
                reader.start()
                with connect(port, fingerprint, delay_hello=True) as channel:
                    peer = frame(channel, "PAIR_REQUEST", code=invite["code"].rsplit(":", 1)[1], label="LAN test")
                    assert peer["type"] == "PAIR_RESPONSE"

                def auth(channel):
                    caps = frame(channel, "AUTH_RESPONSE", device=peer["device"], token=peer["token"])
                    assert caps["type"] == "CAPABILITIES" and caps["open_status"] is True

                with connect(port, fingerprint) as channel:
                    auth(channel)
                    assert frame(channel, "MEDIA_OFFER", id="1" * 32, media={
                        "kind": "url", "url": "https://example.com/watch?t=12"
                    })["type"] == "TRANSFER_COMPLETE"

                with connect(port, fingerprint) as channel:
                    auth(channel)
                    assert frame(channel, "OPEN_STATUS", id="1" * 32) == {
                        "type": "OPEN_RESULT", "status": "skipped",
                    }
                with connect(port, fingerprint) as channel:
                    auth(channel)
                    assert frame(channel, "OPEN_STATUS", id="9" * 32) == {
                        "type": "OPEN_RESULT", "status": "unknown",
                    }

                chunk = b"Veyra LAN data!\x00" * 16_384  # 256 KiB
                assert len(chunk) == 262_144
                blocks = mib * 4
                checksum = hashlib.sha256()
                for _ in range(blocks):
                    checksum.update(chunk)
                media = {"kind": "file", "name": "fixture.bin", "size": len(chunk) * blocks,
                         "sha256": checksum.hexdigest()}
                started = time.monotonic()
                with connect(port, fingerprint) as channel:
                    auth(channel)
                    assert frame(channel, "MEDIA_OFFER", id="2" * 32, media=media)["offset"] == 0
                    assert frame(channel, "FILE_CHUNK", chunk, offset=0, length=len(chunk))["offset"] == len(chunk)

                # Wait for the receiver to observe EOF before opening the resumed transaction.
                time.sleep(0.1)
                with connect(port, fingerprint) as channel:
                    auth(channel)
                    ack = frame(channel, "MEDIA_OFFER", id="2" * 32, media=media)
                    assert ack == {"type": "MEDIA_ACCEPT", "offset": len(chunk)}
                    for index in range(1, blocks):
                        end = frame(channel, "FILE_CHUNK", chunk, offset=index * len(chunk), length=len(chunk))
                        assert end["offset"] == (index + 1) * len(chunk)
                    assert frame(channel, "TRANSFER_COMPLETE")["type"] == "TRANSFER_COMPLETE"

                until = time.monotonic() + 3
                while len(events) < 2 and time.monotonic() < until:
                    time.sleep(0.01)
                assert [event["type"] for event in events] == ["url", "file"]
                with next(inbox.glob("*-fixture.bin")).open("rb") as file:
                    assert hashlib.file_digest(file, "sha256").hexdigest() == media["sha256"]
                elapsed = time.monotonic() - started
                print("PASS: loopback pairing, TLS 1.3, URL, opening receipts and resumed verified file")
                if benchmark:
                    benchmark_urls(port, fingerprint, auth)
                    print(f"{mib} MiB in {elapsed:.3f}s ({mib / elapsed:.2f} MiB/s, loopback including verification)")
            finally:
                if proc.poll() is None:
                    proc.stdin.write('{"type":"stop"}\n')
                    proc.stdin.flush()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                if "reader" in locals():
                    reader.join(timeout=5)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("receiver", type=Path)
    parser.add_argument("--mib", type=int, default=1, choices=range(1, 257), metavar="1..256")
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    raise SystemExit(exercise(args.receiver.resolve(), args.mib, args.benchmark))
