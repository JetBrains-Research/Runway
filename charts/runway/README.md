# Runway Helm Chart

This chart installs Runway with:

- the Runway API service
- the Python worker
- NATS with JetStream through the upstream NATS Helm chart dependency

By default, the chart deploys one service replica and one Python worker replica. Adjust the replica values to scale each component.

For an end-to-end local minikube walkthrough, see the repository [Kubernetes setup guide](../../README.md#deploy-to-kubernetes).

## Install With Bundled NATS

```shell
helm upgrade --install runway oci://ghcr.io/jetbrains-research/runway \
  --namespace runway \
  --create-namespace
```

When installing from the OCI registry, chart dependencies (including NATS) are bundled in the package — no extra setup is needed.

To install from a local checkout instead, add the NATS Helm repository and build dependencies first:

```shell
helm repo add nats https://nats-io.github.io/k8s/helm/charts/
helm dependency build charts/runway
helm upgrade --install runway charts/runway \
  --namespace runway \
  --create-namespace
```

Bundled NATS is enabled by default:

```yaml
nats:
  enabled: true
```

The service creates the required JetStream stream by default. If you manage the stream outside Runway, set:

```yaml
service:
  nats:
    createStream: false
```

## Install With External NATS

Disable bundled NATS and provide the external URL:

```shell
helm upgrade --install runway oci://ghcr.io/jetbrains-research/runway \
  --namespace runway \
  --create-namespace \
  --set nats.enabled=false \
  --set nats.external.url=nats://nats.example.com:4222
```

When `nats.enabled=false`, `nats.external.url` is required. If the Python worker NetworkPolicy is enabled, add egress rules that allow the worker pods to reach your external NATS endpoint.

## Images

Default image repositories point to GHCR:

```yaml
service:
  image:
    repository: ghcr.io/jetbrains-research/runway-service
    tag: ""

workers:
  python:
    image:
      repository: ghcr.io/jetbrains-research/runway-python-worker
      tag: ""
```

An empty tag uses the chart `appVersion`. Override repositories and tags when using custom images.

## Startup Wait Image

The chart uses a small init container image to wait for bundled NATS and the service readiness endpoint during startup:

```yaml
startup:
  waitImage:
    repository: busybox
    tag: "1.36"
    pullPolicy: IfNotPresent
```

Override this image if your cluster mirrors or restricts public container registries.

## Scaling

The chart uses fixed replica counts:

```yaml
service:
  replicas: 1

workers:
  python:
    replicas: 1
```

Scale components by changing these values. The chart does not create autoscaling resources.

## Ingress

Ingress is disabled by default:

```yaml
ingress:
  enabled: false
```

Enable it explicitly and provide values for your cluster:

```yaml
ingress:
  enabled: true
  className: nginx
  hosts:
    - host: runway.example.com
      paths:
        - path: /
          pathType: Prefix
  tls:
    - secretName: runway-tls
      hosts:
        - runway.example.com
```

The chart does not set basic auth, cert-manager issuers, or provider-specific ingress annotations by default. Add annotations only if your cluster needs them.

## Sandboxing Runtime

The Python worker executes user-provided code. For untrusted workloads, use a sandboxing runtime such as gVisor and set:

```yaml
workers:
  python:
    runtimeClassName: gvisor
```

`runtimeClassName` is unset by default because runtime classes are cluster-specific.

## Worker NetworkPolicy

The Python worker NetworkPolicy is enabled by default. It allows:

- health checks from pods in the same namespace
- DNS
- egress to the Runway service (required by the init container that waits for service readiness)
- bundled NATS when `nats.enabled=true`

For external NATS or controlled package mirrors, add egress rules:

```yaml
workers:
  python:
    networkPolicy:
      egress:
        extraRules:
          - to:
              - ipBlock:
                  cidr: 203.0.113.10/32
            ports:
              - protocol: TCP
                port: 4222
```

Kubernetes NetworkPolicy does not match DNS names directly. Use IP ranges, namespace selectors, pod selectors, or your cluster network policy provider's extensions.

## Uninstall

```shell
helm uninstall runway --namespace runway
```
