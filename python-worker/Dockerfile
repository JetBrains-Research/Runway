FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

# Copy project files
COPY pyproject.toml uv.lock ./

# Install dependencies (runtime only)
RUN uv sync --no-group dev

# Copy application code
COPY executor ./executor

# Expose port
EXPOSE 8000

# Run the application
CMD ["uv", "run", "--no-sync", "uvicorn", "executor.app:app", "--host", "0.0.0.0", "--port", "8000"]
