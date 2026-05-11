# Runway

Runway is an open-source service for executing Python code through a queue-backed service and worker architecture. It provides an HTTP gateway, Python workers, and a Helm chart for deploying the system.

This repository is being prepared as the public Runway monorepo. Some public CI, publishing, release, and support documentation is still being assembled.

## Repository layout

```text
service/        Spring Boot WebFlux gateway for the execution API
worker/         Python worker that consumes execution jobs from NATS JetStream
charts/runway/  Helm chart for deploying Runway
docs/           Project documentation
examples/       Example requests, deployments, and integrations
```

## Components

### Service

The service accepts execution requests over HTTP, publishes jobs to NATS JetStream, waits for worker responses, and returns execution results to clients.

Useful commands:

```bash
cd service
./gradlew test
./gradlew bootRun
docker build -t runway-service .
```

See [service/README.md](service/README.md) for service-specific setup, configuration, API, and development details.

### Worker

The worker consumes execution jobs from NATS JetStream, runs Python snippets, publishes responses back to the requested reply subject, and acknowledges processed messages.

Useful commands:

```bash
cd worker
uv sync
uv run ruff check .
uv run pytest
docker build -t runway-worker .
```

See [worker/README.md](worker/README.md) for worker-specific setup, configuration, and development details.

### Helm chart

The Helm chart lives in `charts/runway` and packages the Runway service, worker, and optional bundled NATS dependency.

Useful commands:

```bash
cd charts/runway
helm dependency update
helm lint .
helm template runway .
```

## Local development

For a local end-to-end setup, run NATS with JetStream enabled, start the service, then start one or more workers.

```bash
docker run --rm -p 4222:4222 nats:latest -js
```

The service and worker READMEs contain the component-level configuration and commands.

## License

Runway is licensed under the [MIT License](LICENSE).
