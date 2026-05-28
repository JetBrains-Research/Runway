# K6 Load Test for Runway Service

## Overview

This load test uses k6 to exercise the `/api/v1/execute` and `/api/v1/execute/batch` endpoints with Python code snippets from a JSONL dataset file.

For Runway installation and local setup, start with the repository [README](../../README.md).

The Kubernetes manifests are layered with Kustomize:

- `service/loadtest/k8s/base` is the public base layer. It has no namespace, private registry, image pull secret, or cluster-specific service DNS.
- Environment-specific settings live in overlays under `service/loadtest/k8s/overlays`.
- Users can add their own overlay to set the image, namespace, target URL, resource limits, and load profile.

## Snippet Dataset

The load test ships with a small sample dataset (`service/src/test/resources/sample_snippets.json`) containing a few simple Python exercises. This is intentionally minimal — suitable for verifying the setup works end-to-end, but not representative of realistic workloads.

The sample dataset is derived from the [Muennighoff/mbpp](https://huggingface.co/datasets/Muennighoff/mbpp) dataset, which is a cleaned version of the original [Google Research MBPP benchmark](https://github.com/google-research/google-research/tree/master/mbpp). It is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). If you redistribute or adapt this data, please credit the original authors:

> Austin, J., Odena, A., Nye, M., Bosma, M., Michalewski, H., Dohan, D., Jiang, E., Cai, C. J., Terry, M., Le, Q., & Sutton, C. (2021). *Program Synthesis with Large Language Models*. arXiv:2108.07732.

**To use your own dataset**, replace `service/src/test/resources/sample_snippets.json` with a JSONL file (one JSON object per line) where each entry has at least:

```json
{"task_id": 1, "code": "def add(a, b):\n    return a + b\n", "test_list": ["assert add(2, 3) == 5"]}
```

- `code` (required): Python code to execute.
- `test_list` (optional): List of assertion strings appended to `code` before submission.

The k6 script concatenates `code` and `test_list` entries into a single snippet per request.

## Files

- `k6-script.js` — main k6 test script.
- `Dockerfile` — bundles k6 with the snippet dataset.
- `service/loadtest/k8s/base/configmap.yaml` — default public load profile.
- `service/loadtest/k8s/base/job.yaml` — default public Kubernetes Job.
- `service/loadtest/k8s/overlays/` — environment-specific Kustomize overlays (add your own here).

## Building the Image

Build from the `service/` directory:

```bash
docker build -f loadtest/Dockerfile -t runway-loadtest:local .
```

Or build from the monorepo root:

```bash
docker build -f service/loadtest/Dockerfile -t runway-loadtest:local service
```

If you run the job in a remote Kubernetes cluster, tag and push the image to a registry that the cluster can pull from, then override it in a Kustomize overlay.

## Running Locally

```bash
docker run --rm \
  -e BASE_URL=http://host.docker.internal:8080 \
  runway-loadtest:local
```

For Linux hosts, use a reachable service URL such as `http://localhost:8080` with host networking, or the address of a deployed service.

## Running in Kubernetes

The base layer expects the execution service to be reachable at `http://runway-service:8080` in the same namespace.

```bash
kubectl apply -k service/loadtest/k8s/base
kubectl wait --for=condition=complete job/runway-loadtest --timeout=30m
kubectl logs job/runway-loadtest
kubectl delete -k service/loadtest/k8s/base
```

## Creating an Overlay

Create `service/loadtest/k8s/overlays/<environment>/kustomization.yaml`:

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: runway

resources:
  - ../../base

images:
  - name: runway-loadtest
    newName: ghcr.io/<owner>/runway-loadtest
    newTag: <tag>

patches:
  - path: configmap-patch.yaml
  - path: job-patch.yaml
```

Use `configmap-patch.yaml` to change the load profile:

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: k6-loadtest-config
data:
  batchSize: "10"
  maxVUs: "100"
```

Use `job-patch.yaml` to change the target URL and resources:

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: runway-loadtest
spec:
  template:
    spec:
      containers:
        - name: k6
          env:
            - name: BASE_URL
              value: "https://executor.example.com"
          resources:
            requests:
              cpu: "1"
              memory: "1Gi"
            limits:
              cpu: "2"
              memory: "2Gi"
```

Run the overlay:

```bash
kubectl apply -k service/loadtest/k8s/overlays/<environment>
```

## Load Pattern

The load profile is controlled by environment variables:

| Variable | Default | Description |
|---|---|---|
| `BASE_URL` | `http://localhost:8080` | Target service URL |
| `LOAD_TEST_STAGES` | see configmap | JSON array of k6 ramping-arrival-rate stages |
| `BATCH_SIZE` | `1` | Requests per batch call; `1` uses single-request endpoint |
| `START_RATE` | `1` | Initial request rate (requests/s) |
| `PRE_ALLOCATED_VUS` | `10` | Pre-allocated k6 virtual users |
| `MAX_VUS` | `50` | Maximum k6 virtual users |
| `ERROR_THRESHOLD` | `rate<0.05` | k6 threshold for HTTP error rate |

For local Docker runs, pass these as `-e` flags. For Kubernetes, set them in the base ConfigMap or an overlay patch.

## Output

k6 reports request rates, response times, error rates, active virtual users, and network I/O. The job fails when the configured thresholds are not met.
