import asyncio
import contextlib
import io
import os
import signal
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType

try:
    import resource
except ModuleNotFoundError:
    resource: ModuleType | None = None

from executor.models import ExecuteSnippetRequest, ExecuteSnippetResponse, SnippetExecResult

EXIT_CODE_TIMEOUT = 124
EXEC_MEMORY_LIMIT_MB = int(os.getenv("EXEC_MEMORY_LIMIT_MB", "768"))

process_pool = ProcessPoolExecutor()
_SUPPORTS_SIGALRM = hasattr(signal, "SIGALRM") and hasattr(signal, "setitimer")
_SUPPORTS_RESOURCE_LIMITS = resource is not None and os.name != "nt"


@contextlib.contextmanager
def redirect_stdin(new_stdin: io.StringIO):
    old_stdin = sys.stdin
    try:
        sys.stdin = new_stdin
        yield
    finally:
        sys.stdin = old_stdin


class ExecutionTimeout(Exception):
    pass


@contextlib.contextmanager
def time_limit(seconds: float | None):
    if seconds is None:
        yield
        return

    if seconds <= 0:
        raise ExecutionTimeout("Timeout must be greater than zero")

    if not _SUPPORTS_SIGALRM:
        yield
        return

    def _handle_timeout(signum, frame):
        raise ExecutionTimeout()

    old_handler = signal.signal(signal.SIGALRM, _handle_timeout)
    old_timer = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, *old_timer)
        signal.signal(signal.SIGALRM, old_handler)


def run_snippet_exec(code: str, timeout: float | None = None, stdin: str | None = None):
    _set_memory_limit()

    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    stdin_buf = io.StringIO(stdin or "")

    # fresh environment per snippet
    env = {}

    exit_code = 0

    try:
        with (
            contextlib.redirect_stdout(stdout_buf),
            contextlib.redirect_stderr(stderr_buf),
            redirect_stdin(stdin_buf),
            time_limit(timeout),
        ):
            exec(code, env)

    except ExecutionTimeout:
        return SnippetExecResult(
            stdout=stdout_buf.getvalue(),
            stderr=stderr_buf.getvalue(),
            exit_code=EXIT_CODE_TIMEOUT,
            timeout=True,
        )
    except KeyboardInterrupt:
        raise
    except BaseException:
        exit_code = 1
        traceback.print_exc(file=stderr_buf)

    return SnippetExecResult(
        stdout=stdout_buf.getvalue(),
        stderr=stderr_buf.getvalue(),
        exit_code=exit_code,
    )


def _set_memory_limit():
    """preexec_fn: cap virtual memory in the child process before the snippet runs."""
    if EXEC_MEMORY_LIMIT_MB <= 0 or not _SUPPORTS_RESOURCE_LIMITS:
        return
    try:
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        limit = EXEC_MEMORY_LIMIT_MB * 1024 * 1024
        if hard != resource.RLIM_INFINITY and limit > hard:
            limit = hard
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    except (ValueError, OSError):
        pass


async def execute_snippet(request: ExecuteSnippetRequest) -> ExecuteSnippetResponse:
    """Runs snippet in an isolated subprocess; returns exit code 124 on timeout."""
    try:
        process_options = {}
        if _SUPPORTS_RESOURCE_LIMITS:
            process_options["preexec_fn"] = _set_memory_limit

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-u",
            "-c",
            request.snippet,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **process_options,
        )

        input_bytes = request.stdin.encode() if request.stdin else b""

        comm_task = asyncio.create_task(proc.communicate(input=input_bytes))
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                asyncio.shield(comm_task),
                timeout=request.timeout_seconds(),
            )
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            stdout_bytes, stderr_bytes = await comm_task

            stderr = stderr_bytes.decode() if stderr_bytes else ""
            timeout_msg = f"Execution timed out after {request.timeout_ms} milliseconds"
            stderr = f"{stderr}\n{timeout_msg}" if stderr else timeout_msg

            return ExecuteSnippetResponse(
                exit_code=EXIT_CODE_TIMEOUT,
                stdout=stdout_bytes.decode() if stdout_bytes else "",
                stderr=stderr,
            )

        stdout = stdout_bytes.decode()
        stderr = stderr_bytes.decode()
        exit_code = proc.returncode

        return ExecuteSnippetResponse(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
        )

    except Exception as exc:
        return ExecuteSnippetResponse(
            exit_code=1,
            stdout="",
            stderr=f"Execution error: {type(exc).__name__}: {str(exc)}",
        )


async def execute_snippet_unsafe(request: ExecuteSnippetRequest) -> ExecuteSnippetResponse:
    """Runs snippet via exec() in a ProcessPoolExecutor worker; faster but less isolated."""
    loop = asyncio.get_running_loop()
    try:
        exec_future = loop.run_in_executor(
            process_pool,
            run_snippet_exec,
            request.snippet,
            request.timeout_seconds(),
            request.stdin,
        )
        try:
            if _SUPPORTS_SIGALRM:
                result = await exec_future
            else:
                result = await asyncio.wait_for(exec_future, timeout=request.timeout_seconds())
        except asyncio.TimeoutError:
            timeout_msg = f"Execution timed out after {request.timeout_ms} milliseconds"
            return ExecuteSnippetResponse(
                exit_code=EXIT_CODE_TIMEOUT,
                stdout="",
                stderr=timeout_msg,
            )

        stdout = result.stdout
        stderr = result.stderr
        exit_code = result.exit_code
        is_timeout = result.timeout

        if is_timeout:
            timeout_msg = f"Execution timed out after {request.timeout_ms} milliseconds"
            stderr = f"{stderr}\n{timeout_msg}" if stderr else timeout_msg

        return ExecuteSnippetResponse(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
        )

    except BaseException as exc:
        return ExecuteSnippetResponse(
            exit_code=1,
            stdout="",
            stderr=f"Execution error: {type(exc).__name__}: {str(exc)}",
        )


def shutdown_process_pool() -> None:
    process_pool.shutdown(wait=False, cancel_futures=True)
