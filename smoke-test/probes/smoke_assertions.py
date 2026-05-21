import json
import os
import sys
import time
import urllib.error
import urllib.request

service_container = os.environ["SERVICE_CONTAINER"]
worker_container = os.environ["WORKER_CONTAINER"]
request_body = os.environ["REQUEST_BODY"]
expected_stdout = os.environ["EXPECTED_STDOUT"]


def wait_for_worker_health() -> None:
    deadline = time.time() + 60
    last_error = None

    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://{worker_container}:8000/health", timeout=2) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if response.status == 200 and payload == {"status": "healthy"}:
                    print("Worker is healthy")
                    return
                last_error = f"unexpected health payload: {payload}"
        except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
            last_error = exc
        time.sleep(2)

    raise SystemExit(f"Worker did not become healthy: {last_error}")


def execute_hello_world() -> None:
    body = request_body.encode("utf-8")
    request = urllib.request.Request(
        f"http://{service_container}:8080/api/v1/execute",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))

    print(json.dumps(payload, indent=2))

    if response.status != 200:
        raise SystemExit(f"Unexpected execution status: {response.status}")
    if payload.get("exitCode") != 0:
        raise SystemExit(f"Unexpected execution response: {payload}")
    if payload.get("stdout") != expected_stdout:
        raise SystemExit(f"Unexpected stdout: {payload}")
    if payload.get("stderr") not in ("", None):
        raise SystemExit(f"Unexpected stderr: {payload}")


wait_for_worker_health()
execute_hello_world()
print("Docker smoke test passed")
