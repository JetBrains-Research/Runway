import os
import socket
import sys
import time

nats_container = os.environ["NATS_CONTAINER"]
deadline = time.time() + 30
last_error = None

while time.time() < deadline:
    try:
        with socket.create_connection((nats_container, 4222), timeout=2):
            print("NATS is reachable")
            sys.exit(0)
    except OSError as exc:
        last_error = exc
        time.sleep(1)

raise SystemExit(f"NATS did not become reachable: {last_error}")
