import argparse
import json
import subprocess
import sys
import textwrap
from collections.abc import Iterable


DEFAULT_NETWORK = "runway-smoke"
DEFAULT_NATS_CONTAINER = "runway-nats"
DEFAULT_SERVICE_CONTAINER = "runway-service"
DEFAULT_WORKER_CONTAINER = "runway-python-worker"
DEFAULT_SERVICE_IMAGE = "runway-service:smoke"
DEFAULT_WORKER_IMAGE = "runway-python-worker:smoke"
DEFAULT_NATS_IMAGE = "nats:2-alpine"


def run(args: Iterable[str], *, input_text: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    command = [*args]
    print(f"+ {' '.join(command)}", flush=True)
    return subprocess.run(
        command,
        check=check,
        input=input_text,
        text=True,
    )


def docker(*args: str, input_text: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(("docker", *args), input_text=input_text, check=check)


def docker_output(*args: str) -> list[str]:
    result = subprocess.run(
        ["docker", *args],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def container_exists(name: str) -> bool:
    return name in docker_output("ps", "-a", "--format", "{{.Names}}")


def network_exists(name: str) -> bool:
    return name in docker_output("network", "ls", "--format", "{{.Name}}")


def remove_container(name: str) -> None:
    if container_exists(name):
        docker("rm", "-f", name)


def remove_network(name: str) -> None:
    if network_exists(name):
        docker("network", "rm", name)


def run_probe(network: str, worker_image: str, code: str) -> None:
    docker(
        "run",
        "--rm",
        "-i",
        "--network",
        network,
        "--entrypoint",
        "python",
        worker_image,
        "-",
        input_text=textwrap.dedent(code),
    )


def wait_for_nats(network: str, worker_image: str, nats_container: str) -> None:
    run_probe(
        network,
        worker_image,
        f"""
        import socket
        import sys
        import time

        deadline = time.time() + 30
        last_error = None

        while time.time() < deadline:
            try:
                with socket.create_connection(("{nats_container}", 4222), timeout=2):
                    print("NATS is reachable")
                    sys.exit(0)
            except OSError as exc:
                last_error = exc
                time.sleep(1)

        raise SystemExit(f"NATS did not become reachable: {{last_error}}")
        """,
    )


def wait_for_service(network: str, worker_image: str, service_container: str) -> None:
    run_probe(
        network,
        worker_image,
        f"""
        import json
        import sys
        import time
        import urllib.error
        import urllib.request

        deadline = time.time() + 60
        last_error = None

        while time.time() < deadline:
            try:
                with urllib.request.urlopen("http://{service_container}:8080/actuator/health", timeout=2) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                    if response.status == 200 and payload.get("status") == "UP":
                        print("Service is healthy")
                        sys.exit(0)
                    last_error = f"unexpected health payload: {{payload}}"
            except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
                last_error = exc
            time.sleep(2)

        raise SystemExit(f"Service did not become healthy: {{last_error}}")
        """,
    )


def run_smoke_assertions(network: str, worker_image: str, service_container: str, worker_container: str) -> None:
    request_body = json.dumps(
        {
            "snippet": 'print("hello from Runway")',
            "timeoutMs": 5000,
            "executionType": "safe",
        },
    )
    expected_stdout = "hello from Runway\n"

    run_probe(
        network,
        worker_image,
        f"""
        import json
        import sys
        import time
        import urllib.error
        import urllib.request

        def wait_for_worker_health() -> None:
            deadline = time.time() + 60
            last_error = None

            while time.time() < deadline:
                try:
                    with urllib.request.urlopen("http://{worker_container}:8000/health", timeout=2) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                        if response.status == 200 and payload == {{"status": "healthy"}}:
                            print("Worker is healthy")
                            return
                        last_error = f"unexpected health payload: {{payload}}"
                except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
                    last_error = exc
                time.sleep(2)

            raise SystemExit(f"Worker did not become healthy: {{last_error}}")

        def execute_hello_world() -> None:
            body = {request_body!r}.encode("utf-8")
            request = urllib.request.Request(
                "http://{service_container}:8080/api/v1/execute",
                data=body,
                headers={{"Content-Type": "application/json"}},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))

            print(json.dumps(payload, indent=2))

            if response.status != 200:
                raise SystemExit(f"Unexpected execution status: {{response.status}}")
            if payload.get("exitCode") != 0:
                raise SystemExit(f"Unexpected execution response: {{payload}}")
            if payload.get("stdout") != {expected_stdout!r}:
                raise SystemExit(f"Unexpected stdout: {{payload}}")
            if payload.get("stderr") not in ("", None):
                raise SystemExit(f"Unexpected stderr: {{payload}}")

        wait_for_worker_health()
        execute_hello_world()
        print("Docker smoke test passed")
        """,
    )


def show_logs(container_names: Iterable[str]) -> None:
    docker("ps", "-a", check=False)
    for name in container_names:
        if container_exists(name):
            docker("logs", name, check=False)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build and smoke-test Runway Docker images.")
    parser.add_argument("--network", default=DEFAULT_NETWORK)
    parser.add_argument("--nats-container", default=DEFAULT_NATS_CONTAINER)
    parser.add_argument("--service-container", default=DEFAULT_SERVICE_CONTAINER)
    parser.add_argument("--worker-container", default=DEFAULT_WORKER_CONTAINER)
    parser.add_argument("--service-image", default=DEFAULT_SERVICE_IMAGE)
    parser.add_argument("--worker-image", default=DEFAULT_WORKER_IMAGE)
    parser.add_argument("--nats-image", default=DEFAULT_NATS_IMAGE)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    containers = [args.worker_container, args.service_container, args.nats_container]

    try:
        for container in containers:
            remove_container(container)
        remove_network(args.network)

        docker("build", "-t", args.service_image, "service")
        docker("build", "-t", args.worker_image, "python-worker")
        docker("pull", args.nats_image)
        docker("network", "create", "--internal", args.network)
        docker(
            "run",
            "-d",
            "--name",
            args.nats_container,
            "--network",
            args.network,
            args.nats_image,
            "-js",
        )
        wait_for_nats(args.network, args.worker_image, args.nats_container)

        docker(
            "run",
            "-d",
            "--name",
            args.service_container,
            "--network",
            args.network,
            "-e",
            f"NATS_URL=nats://{args.nats_container}:4222",
            "-e",
            "SERVICE_TIMEOUT=10",
            args.service_image,
        )
        wait_for_service(args.network, args.worker_image, args.service_container)

        docker(
            "run",
            "-d",
            "--name",
            args.worker_container,
            "--network",
            args.network,
            "-e",
            f"NATS_URL=nats://{args.nats_container}:4222",
            "-e",
            "UV_CACHE_DIR=/tmp/.uv-cache",
            args.worker_image,
        )
        run_smoke_assertions(args.network, args.worker_image, args.service_container, args.worker_container)
        return 0
    except Exception:
        print("Docker smoke test failed", file=sys.stderr)
        show_logs(containers)
        raise
    finally:
        for container in containers:
            remove_container(container)
        remove_network(args.network)


if __name__ == "__main__":
    raise SystemExit(main())
