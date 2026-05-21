import argparse
import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path


DEFAULT_NETWORK = "runway-smoke"
DEFAULT_NATS_CONTAINER = "runway-nats"
DEFAULT_SERVICE_CONTAINER = "runway-service"
DEFAULT_WORKER_CONTAINER = "runway-python-worker"
DEFAULT_SERVICE_IMAGE = "runway-service:smoke"
DEFAULT_WORKER_IMAGE = "runway-python-worker:smoke"
DEFAULT_NATS_IMAGE = "nats:2-alpine"

PROBES_DIR = Path(__file__).parent / "probes"


def run(args: Iterable[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    command = [*args]
    print(f"+ {' '.join(command)}", flush=True)
    return subprocess.run(command, check=check, text=True)


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(("docker", *args), check=check)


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


def run_probe(network: str, worker_image: str, script: Path, env: dict[str, str] | None = None) -> None:
    env_args: list[str] = []
    for key, value in (env or {}).items():
        env_args += ["-e", f"{key}={value}"]
    docker(
        "run",
        "--rm",
        "--network",
        network,
        "--entrypoint",
        "python",
        "-v",
        f"{script.resolve()}:/probe.py:ro",
        *env_args,
        worker_image,
        "/probe.py",
    )


def wait_for_nats(network: str, worker_image: str, nats_container: str) -> None:
    run_probe(
        network,
        worker_image,
        PROBES_DIR / "wait_for_nats.py",
        {"NATS_CONTAINER": nats_container},
    )


def wait_for_service(network: str, worker_image: str, service_container: str) -> None:
    run_probe(
        network,
        worker_image,
        PROBES_DIR / "wait_for_service.py",
        {"SERVICE_CONTAINER": service_container},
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
        PROBES_DIR / "smoke_assertions.py",
        {
            "SERVICE_CONTAINER": service_container,
            "WORKER_CONTAINER": worker_container,
            "REQUEST_BODY": request_body,
            "EXPECTED_STDOUT": expected_stdout,
        },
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
