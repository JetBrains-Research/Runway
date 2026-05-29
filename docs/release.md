# Release Process

Runway releases are expected to version the service, Python worker, and Helm
chart together.

## Versioning

Before 1.0, use semver-like `0.x.y` versions:

- Increment `y` for fixes and documentation-only release corrections.
- Increment `x` for user-visible behavior, API, chart, or deployment changes.
- Avoid breaking public APIs and chart values without documenting the migration.

The version should be kept in sync across:

- `charts/runway/Chart.yaml` `version`
- `charts/runway/Chart.yaml` `appVersion`
- published service and worker image tags
- GitHub release tag, using `vX.Y.Z`

## Release Checklist

1. Confirm CI is green on `main`, and confirm CodeQL is green if GitHub Code
   Security is enabled for the repository.
2. Confirm no private hosts, private registries, internal namespaces, secrets, or
   JetBrains-only deployment assumptions are present in the release snapshot.
3. Run the service, Python worker, and Helm chart checks from
   [CONTRIBUTING.md](../CONTRIBUTING.md).
4. Update `charts/runway/Chart.yaml`.
5. Create a signed Git tag named `vX.Y.Z` and push it — the Release workflow automatically
   builds and publishes both images to GHCR. Verify the workflow run in the
   [Actions tab](../../actions/workflows/release.yml).
6. Create a GitHub release with upgrade notes and image tags.
7. Verify the README and Helm installation instructions against the published
   artifacts.

Publishing workflows should not run on untrusted pull requests and should use
GitHub Actions secrets or trusted publishing mechanisms only from protected
branches or tags.
