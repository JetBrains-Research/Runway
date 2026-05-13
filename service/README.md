# Runway Service

A Spring Boot WebFlux **gateway** for distributed Python code execution. It accepts REST requests, publishes execution tasks to [NATS JetStream](https://docs.nats.io/nats-concepts/jetstream),
and returns results from worker processes. The service does not execute Python itself — it is the frontend that handles HTTP, routing, timeouts, and observability.

For an end-to-end Runway setup, start with the repository [README](../README.md).

## Contents

- [Architecture](#architecture)
- [Prerequisites](#prerequisites)
- [Running locally](#running-locally)
- [Docker](#docker)
- [Configuration](#configuration)
- [API](#api)
- [Error handling](#error-handling)
- [Running tests](#running-tests)

## Architecture

```
REST Client
  → POST /api/v1/execute (or /execute/batch)
  → ExecutionService         — dispatches requests; parallel coroutines for batches
  → ExecutionQueueService    — publishes to NATS JetStream; awaits per-request inbox reply
      → NATS JetStream stream (execution_requests)
          → Workers          — consume tasks, execute Python, reply to inbox
  ← REST response
```

**Request lifecycle:**

1. The service creates a unique NATS inbox (`_INBOX.*`) per request and subscribes to it.
2. It publishes an `ExecutionTaskMessage` to the JetStream stream, embedding the snippet, timeout, stdin, execution type, and the inbox address as the reply subject.
3. A worker consumes the task, executes it, and publishes the `ExecutionResponse` to the inbox.
4. The service receives the reply, unsubscribes, and returns the HTTP response.

If no reply arrives within `SERVICE_TIMEOUT` seconds, the request is written to the Dead Letter Queue (DLQ) and the caller receives a timeout error response (`exitCode: 1`).

**DLQ:** A separate JetStream stream (`<stream>_dlq`) backed by persistent file storage. Failed and timed-out requests can be inspected and removed via the DLQ endpoints.

**Workers:** Workers, including the Python worker in `../python-worker`, consume from the JetStream stream and reply to the inbox in each message.
The service is worker-agnostic — it forwards `executionType` as-is, and workers implement the distinction between `"safe"` and `"unsafe"` execution environments.

## Prerequisites

- **JDK 21+** (only needed if running without Docker)
- **NATS server with JetStream enabled**

Start a local NATS server with Docker:

```bash
docker run --rm -p 4222:4222 nats:latest -js
```

The service auto-creates the required JetStream streams at startup when `NATS_CREATE_STREAM=true` (the default).

## Running locally

**1. Start NATS:**

```bash
docker run --rm -p 4222:4222 nats:latest -js
```

**2. Build and run:**

```bash
./gradlew bootRun
```

The service starts on port `8080`. Check it's up:

```bash
curl http://localhost:8080/actuator/health
```

**3. Send a request** (a worker must be running to get a real execution result; without one, the request will time out and land in the DLQ):

```bash
curl -s -X POST http://localhost:8080/api/v1/execute \
  -H 'Content-Type: application/json' \
  -d '{"snippet": "print(\"hello\")", "timeoutMs": 5000}' | jq
```

## Docker

**Build:**

```bash
docker build -t runway-service .
```

**Run** (pointing at a local NATS server):

```bash
docker run --rm \
  -e NATS_URL=nats://host.docker.internal:4222 \
  -p 8080:8080 \
  runway-service
```

The published image is available at `ghcr.io/<owner>/runway-service`.

## Configuration

All settings are configured via environment variables:

| Variable | Default | Description |
|---|---|---|
| `NATS_URL` | `nats://localhost:4222` | NATS server URL |
| `NATS_STREAM` | `execution_requests` | JetStream stream name (DLQ stream is `<name>_dlq`) |
| `NATS_SUBJECT` | `execution.requests` | Subject for task dispatch |
| `NATS_CREATE_STREAM` | `true` | Auto-create streams on startup |
| `NATS_DLQ_MAX_BYTES` | `5368709120` (5 GB) | Max DLQ stream disk usage |
| `SERVICE_TIMEOUT` | `15` | Per-request timeout in seconds |
| `LOG_LEVEL` | `DEBUG` | Logging level for `com.jetbrains.research` |

## API

All endpoints are under `/api/v1`. Request and response bodies are JSON (`Content-Type: application/json`).

### Execute a snippet

**`POST /api/v1/execute`**

**Request:**

```json
{
  "snippet": "print('Hello, World!')",
  "timeoutMs": 5000,
  "stdin": null,
  "executionType": "safe"
}
```

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `snippet` | string | yes | — | Python code to execute |
| `timeoutMs` | integer | no | `5000` | Worker-side execution timeout in ms |
| `stdin` | string | no | `null` | Standard input passed to the snippet |
| `executionType` | string | no | `"safe"` | `"safe"` or `"unsafe"` — forwarded to workers unchanged |

**Response `200 OK`:**

```json
{
  "exitCode": 0,
  "stdout": "Hello, World!\n",
  "stderr": "",
  "executionTimeMs": 150
}
```

A successful HTTP response does not imply the snippet ran without errors — check `exitCode` and `stderr`. If the worker does not reply within `SERVICE_TIMEOUT` seconds, the response is:

```json
{
  "exitCode": 1,
  "stdout": "",
  "stderr": "Timed out waiting for execution response, timeout value: 15 seconds"
}
```

### Execute a batch

**`POST /api/v1/execute/batch`**

Executes multiple snippets in parallel. Requests are dispatched concurrently; the response always contains one entry per input, in order.

**Request:**

```json
{
  "requests": [
    { "snippet": "print(1 + 1)", "timeoutMs": 2000 },
    { "snippet": "import time; time.sleep(10)", "timeoutMs": 5000 }
  ],
  "batchTimeoutMs": 6000
}
```

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `requests` | array | yes | — | List of execution requests (same format as single execute; must be non-empty) |
| `batchTimeoutMs` | integer | no | `30000` | Hard deadline for the entire batch in ms |

**Response `200 OK`:**

```json
{
  "responses": [
    { "exitCode": 0, "stdout": "2\n", "stderr": "", "executionTimeMs": 120 },
    { "exitCode": 1, "stdout": "", "stderr": "Batch timeout: execution did not complete within 6000ms", "executionTimeMs": null }
  ]
}
```

Individual requests that exceed `batchTimeoutMs` return an error entry — the batch itself always returns `200 OK`. Both `timeoutMs` (per-request, enforced by workers) and `batchTimeoutMs` (total wall-clock time, enforced by this service) apply simultaneously.

### Dead Letter Queue (DLQ)

Requests that time out waiting for a worker reply are written to the DLQ. The DLQ is a separate JetStream stream backed by persistent file storage; messages survive service restarts.

**`POST /api/v1/dlq?limit=100`** — fetch and **remove** up to `limit` messages (default `100`, max `1000`). Fetching is destructive: messages are deleted from the stream after retrieval.

**Response `200 OK`:**

```json
[
  {
    "jobId": "3e4f1a2b-...",
    "reason": "timeout after 15 seconds",
    "request": {
      "snippet": "...",
      "timeoutMs": 5000,
      "stdin": null,
      "executionType": "safe"
    }
  }
]
```

**`DELETE /api/v1/dlq`** — purge all DLQ messages without returning them. Returns `204 No Content`.

### Health & metrics

| Endpoint | Description |
|---|---|
| `GET /actuator/health` | Spring Boot health check |
| `GET /actuator/metrics` | Micrometer metrics list |
| `GET /actuator/prometheus` | Prometheus-format scrape endpoint |

**Custom metrics exposed via Prometheus:**

| Metric | Type | Description |
|---|---|---|
| `execution_queue_requests_total` | counter | Total requests dispatched to NATS |
| `execution_queue_failures_total` | counter | Requests that timed out or encountered an error |
| `execution_queue_request_duration` | timer | End-to-end latency (p50 / p95 / p99 percentiles) |
| `execution_requests_in_flight` | gauge | Currently in-flight requests (per instance; sum across replicas in Prometheus) |

## Error handling

All errors return a consistent JSON body:

```json
{
  "error": "Bad Request",
  "message": "Invalid execution type: INVALID. Must be SAFE or UNSAFE",
  "status": 400,
  "exceptionType": "IllegalArgumentException"
}
```

| Status | Cause |
|---|---|
| `400` | Malformed JSON, invalid field values, empty batch requests list |
| `404` | Unknown endpoint |
| `500` | Unexpected service error |

Execution failures (worker errors, timeouts) are **not** HTTP errors — they return `200 OK` with `exitCode != 0` and a description in `stderr`.

## Running tests

Tests mock all external dependencies and run without a NATS server:

```bash
./gradlew test
```

Test classes:

| Class | What it covers |
|---|---|
| `ExecutionQueueServiceTest` | NATS publish/subscribe, DLQ routing, timeout handling |
| `ExecutionServiceTest` | Batch dispatch, validation, exception wrapping |
| `ExecutionControllerTest` | HTTP layer, request deserialization, error mapping |
| `DlqControllerTest` | DLQ fetch and purge endpoints |

## License

MIT — see [../LICENSE](../LICENSE).
