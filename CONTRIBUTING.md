# Contributing to Runway

Thanks for your interest in improving Runway.

Runway is a monorepo with the service, Python worker, Helm chart, documentation,
and examples in one repository. Please keep changes focused and include the
checks that match the component you are changing.

## Getting Started

1. Fork the repository and create a branch for your change.
2. Read the component documentation:
   - [service/README.md](service/README.md)
   - [python-worker/README.md](python-worker/README.md)
   - [charts/runway/README.md](charts/runway/README.md)
   - [docs/README.md](docs/README.md)
3. Make the smallest change that solves the issue.
4. Install the commit hooks:

   ```bash
   uv tool install pre-commit
   pre-commit install
   ```

5. Run the relevant local checks before opening a pull request.

To run the same formatting and hygiene hooks on the whole repository:

```bash
pre-commit run --all-files
```

## Local Checks

For service changes:

```bash
cd service
./gradlew ktlintCheck test bootJar
docker build -t runway-service:local .
```

On Windows PowerShell, use `.\gradlew.bat` instead of `./gradlew`.

For Python worker changes:

```bash
cd python-worker
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
docker build -t runway-python-worker:local .
```

For Helm chart changes:

```bash
helm dependency build charts/runway
helm lint charts/runway
helm template runway charts/runway
```

## Pull Requests

Please include:

- A short description of the change.
- The reason the change is needed.
- Tests or checks you ran.
- Documentation updates when behavior, configuration, or public APIs change.

## Issues

GitHub Issues are enabled for bugs, feature requests, and best-effort support
questions. Please use the issue templates so maintainers have enough context to
triage the report.

Do not report security vulnerabilities in public issues. See
[SECURITY.md](SECURITY.md) instead.

## License

By contributing to Runway, you agree that your contribution will be licensed
under the repository's [MIT License](LICENSE).
