import json
import os
import sys
import time
import urllib.error
import urllib.request

service_container = os.environ["SERVICE_CONTAINER"]
deadline = time.time() + 60
last_error = None

while time.time() < deadline:
    try:
        with urllib.request.urlopen(f"http://{service_container}:8080/actuator/health", timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
            if response.status == 200 and payload.get("status") == "UP":
                print("Service is healthy")
                sys.exit(0)
            last_error = f"unexpected health payload: {payload}"
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        last_error = exc
    time.sleep(2)

raise SystemExit(f"Service did not become healthy: {last_error}")
