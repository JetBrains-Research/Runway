import asyncio
import time

import pytest

from executor.execution import EXIT_CODE_TIMEOUT, execute_snippet, execute_snippet_unsafe
from executor.models import ExecuteSnippetRequest


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_success(executor) -> None:
    message = "Hello World"
    request = ExecuteSnippetRequest(
        job_id="job-1",
        snippet=f"print('{message}')",
        timeout_ms=5000,
    )
    response = await executor(request)
    assert response.exit_code == 0
    assert message in response.stdout


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_timeout_partial_output(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-2",
        snippet="import time; time.sleep(2); print('Should not see this')",
        timeout_ms=1000,
    )
    response = await executor(request)

    assert "Execution timed out" in response.stderr
    assert response.exit_code == EXIT_CODE_TIMEOUT


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_stdin_roundtrip(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-3",
        snippet="import sys; print(sys.stdin.read())",
        stdin="secret_input",
        timeout_ms=2000,
    )
    response = await executor(request)
    assert response.exit_code == 0
    assert "secret_input" in response.stdout


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_nonblocking(executor) -> None:
    """Verifies that the event loop remains responsive during long execution."""
    request = ExecuteSnippetRequest(
        job_id="job-4",
        snippet="import time; time.sleep(2); print('finished')",
        timeout_seconds=5,
    )

    task = asyncio.create_task(executor(request))
    start_time = time.time()
    await asyncio.sleep(0.1)
    elapsed_time = time.time() - start_time
    await task

    assert elapsed_time < 0.5, f"Event loop was blocked! slept for 0.1s but took {elapsed_time:.2f}s."


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_runtime_exception(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-5",
        snippet="raise ValueError('something went wrong')",
        timeout_ms=5000,
    )
    response = await executor(request)
    assert response.exit_code != 0
    assert "ValueError" in response.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_syntax_error(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-6",
        snippet="1 +* 2",
        timeout_ms=5000,
    )
    response = await executor(request)
    assert response.exit_code != 0
    assert "SyntaxError" in response.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_stderr_output(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-7",
        snippet="import sys; sys.stderr.write('error msg')",
        timeout_ms=5000,
    )
    response = await executor(request)
    assert response.exit_code == 0
    assert "error msg" in response.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_both_stdout_and_stderr(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-8",
        snippet="import sys\nprint('out')\nsys.stderr.write('err')\n",
        timeout_ms=5000,
    )
    response = await executor(request)
    assert response.exit_code == 0
    assert "out" in response.stdout
    assert "err" in response.stderr


@pytest.mark.asyncio
async def test_execute_explicit_exit_code() -> None:
    """Safe subprocess mode preserves the exit code passed to sys.exit()."""
    request = ExecuteSnippetRequest(
        job_id="job-9",
        snippet="import sys; sys.exit(42)",
        timeout_ms=5000,
    )
    response = await execute_snippet(request)
    assert response.exit_code == 42


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", [execute_snippet, execute_snippet_unsafe])
async def test_execute_empty_snippet(executor) -> None:
    request = ExecuteSnippetRequest(
        job_id="job-10",
        snippet="",
        timeout_ms=5000,
    )
    response = await executor(request)
    assert response.exit_code == 0
    assert response.stdout == ""
    assert response.stderr == ""
