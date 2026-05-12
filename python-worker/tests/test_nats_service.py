import asyncio
import os
from unittest.mock import AsyncMock, Mock, patch

import pytest
from nats.aio.msg import Msg
from nats.errors import Error as NatsError

from executor.models import ExecuteSnippetRequest, ExecuteSnippetResponse, ExecutionType
from executor.nats_service import NatsService, NatsSettings, load_nats_settings


@pytest.fixture
def nats_settings():
    return NatsSettings(
        url="nats://localhost:4222",
        stream="test_stream",
        subject="test.subject",
        durable="test_durable",
        ack_wait_seconds=10,
        max_deliver=3,
        batch_size=1,
    )


@pytest.fixture
def mock_nats_connection():
    mock_nc = AsyncMock()
    mock_js = AsyncMock()
    mock_psub = AsyncMock()

    mock_nc.jetstream = Mock(return_value=mock_js)
    mock_js.pull_subscribe.return_value = mock_psub

    return mock_nc, mock_js, mock_psub


@pytest.mark.asyncio
async def test_nats_service_start(nats_settings, mock_nats_connection):
    mock_nc, mock_js, mock_psub = mock_nats_connection

    with patch("executor.nats_service.nats.connect", return_value=mock_nc):
        service = NatsService(nats_settings)
        await service.start()

        assert service._nc == mock_nc
        assert service._js == mock_js
        assert service._psub == mock_psub
        assert service._running is True

        mock_js.add_consumer.assert_called_once()
        mock_js.pull_subscribe.assert_called_once_with(
            nats_settings.subject,
            durable=nats_settings.durable,
            stream=nats_settings.stream,
        )

        await service.stop()


@pytest.mark.asyncio
async def test_nats_service_stop(nats_settings, mock_nats_connection):
    mock_nc, mock_js, mock_psub = mock_nats_connection

    with patch("executor.nats_service.nats.connect", return_value=mock_nc):
        service = NatsService(nats_settings)
        await service.start()
        await service.stop()

        assert service._running is False
        mock_psub.unsubscribe.assert_called_once()
        mock_nc.drain.assert_called_once()
        mock_nc.close.assert_called_once()


@pytest.mark.asyncio
async def test_handle_message_safe_execution(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    request = ExecuteSnippetRequest(
        job_id="test-job-1",
        snippet="print('hello')",
        timeout_ms=5000,
        execution_type=ExecutionType.SAFE,
        reply_to="test.reply",
    )

    mock_msg = Mock(spec=Msg)
    mock_msg.data = request.model_dump_json().encode()
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    with patch("executor.nats_service.execute_snippet") as mock_execute:
        mock_execute.return_value = ExecuteSnippetResponse(
            exit_code=0,
            stdout="hello\n",
            stderr="",
        )

        await service._handle_message(mock_msg)

        mock_execute.assert_called_once()
        call_args = mock_execute.call_args[0][0]
        assert call_args.job_id == "test-job-1"
        assert call_args.execution_type == ExecutionType.SAFE

        service._nc.publish.assert_called_once()
        reply_subject, payload = service._nc.publish.call_args[0]
        assert reply_subject == "test.reply"

        mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_handle_message_unsafe_execution(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    request = ExecuteSnippetRequest(
        job_id="test-job-2",
        snippet="import os; os.system('ls')",
        timeout_ms=5000,
        execution_type=ExecutionType.UNSAFE,
        reply_to="test.reply",
    )

    mock_msg = Mock(spec=Msg)
    mock_msg.data = request.model_dump_json().encode()
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    with patch("executor.nats_service.execute_snippet_unsafe") as mock_execute_unsafe:
        mock_execute_unsafe.return_value = ExecuteSnippetResponse(
            exit_code=0,
            stdout="file1.txt\n",
            stderr="",
        )

        await service._handle_message(mock_msg)

        mock_execute_unsafe.assert_called_once()
        call_args = mock_execute_unsafe.call_args[0][0]
        assert call_args.job_id == "test-job-2"
        assert call_args.execution_type == ExecutionType.UNSAFE

        mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_handle_message_validation_error(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    mock_msg = Mock(spec=Msg)
    mock_msg.data = b'{"invalid": "data"}'
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    await service._handle_message(mock_msg)

    mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_handle_message_no_reply_to(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    request = ExecuteSnippetRequest(
        job_id="test-job-3",
        snippet="print('hello')",
        timeout_ms=5000,
        reply_to=None,
    )

    mock_msg = Mock(spec=Msg)
    mock_msg.data = request.model_dump_json().encode()
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    with patch("executor.nats_service.execute_snippet") as mock_execute:
        mock_execute.return_value = ExecuteSnippetResponse(
            exit_code=0,
            stdout="hello\n",
            stderr="",
        )

        await service._handle_message(mock_msg)

        mock_execute.assert_called_once()

        service._nc.publish.assert_not_called()

        mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_handle_message_execution_exception(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    request = ExecuteSnippetRequest(
        job_id="test-job-4",
        snippet="print('hello')",
        timeout_ms=5000,
        reply_to="test.reply",
    )

    mock_msg = Mock(spec=Msg)
    mock_msg.data = request.model_dump_json().encode()
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    with patch("executor.nats_service.execute_snippet") as mock_execute:
        mock_execute.side_effect = RuntimeError("Unexpected error")

        await service._handle_message(mock_msg)

        service._nc.publish.assert_called_once()
        _, payload = service._nc.publish.call_args[0]
        response = ExecuteSnippetResponse.model_validate_json(payload)
        assert response.exit_code == 1
        assert "RuntimeError" in response.stderr

        mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_respond_handles_nats_error(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._nc.publish.side_effect = NatsError("Connection lost")
    service._running = False

    mock_msg = Mock(spec=Msg)
    mock_msg.subject = "test.subject"

    response = ExecuteSnippetResponse(exit_code=0, stdout="test", stderr="")

    await service._respond(mock_msg, response, "test.reply")


@pytest.mark.asyncio
async def test_ack_handles_nats_error(nats_settings):
    mock_msg = Mock(spec=Msg)
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock(side_effect=NatsError("Connection lost"))

    await NatsService._ack(mock_msg)


@pytest.mark.asyncio
async def test_worker_loop_processes_batch(nats_settings, mock_nats_connection):
    mock_nc, mock_js, mock_psub = mock_nats_connection

    request = ExecuteSnippetRequest(
        job_id="batch-job-1",
        snippet="print('batch')",
        timeout_ms=5000,
        reply_to="test.reply",
    )

    mock_msg = Mock(spec=Msg)
    mock_msg.data = request.model_dump_json().encode()
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    mock_psub.fetch.side_effect = [
        [mock_msg],
        asyncio.TimeoutError(),
    ]

    with patch("executor.nats_service.nats.connect", return_value=mock_nc):
        with patch("executor.nats_service.execute_snippet") as mock_execute:
            mock_execute.return_value = ExecuteSnippetResponse(
                exit_code=0,
                stdout="batch\n",
                stderr="",
            )

            service = NatsService(nats_settings)
            await service.start()

            await asyncio.sleep(0.1)

            await service.stop()

            assert mock_psub.fetch.call_count >= 1

            assert mock_execute.call_count >= 1


@pytest.mark.asyncio
async def test_worker_loop_handles_nats_error(nats_settings, mock_nats_connection):
    mock_nc, mock_js, mock_psub = mock_nats_connection

    mock_psub.fetch.side_effect = [
        NatsError("Temporary error"),
        [],
        asyncio.TimeoutError(),
    ]

    with patch("executor.nats_service.nats.connect", return_value=mock_nc):
        service = NatsService(nats_settings)
        await service.start()

        await asyncio.sleep(1.2)

        await service.stop()

        assert mock_psub.fetch.call_count >= 2


@pytest.mark.asyncio
async def test_handle_message_with_stdin(nats_settings):
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    request = ExecuteSnippetRequest(
        job_id="test-job-stdin",
        snippet="import sys; print(sys.stdin.read())",
        stdin="hello from stdin",
        timeout_ms=5000,
        execution_type=ExecutionType.SAFE,
        reply_to="test.reply",
    )

    mock_msg = Mock(spec=Msg)
    mock_msg.data = request.model_dump_json().encode()
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    with patch("executor.nats_service.execute_snippet") as mock_execute:
        mock_execute.return_value = ExecuteSnippetResponse(exit_code=0, stdout="hello from stdin\n", stderr="")

        await service._handle_message(mock_msg)

        call_args = mock_execute.call_args[0][0]
        assert call_args.stdin == "hello from stdin"
        mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_handle_message_validation_error_no_publish(nats_settings):
    """Validation errors should not publish a response (no reply_to available), but must ack."""
    service = NatsService(nats_settings)
    service._nc = AsyncMock()
    service._running = False

    mock_msg = Mock(spec=Msg)
    mock_msg.data = b'{"invalid": "data"}'
    mock_msg.subject = "test.subject"
    mock_msg.ack = AsyncMock()

    await service._handle_message(mock_msg)

    service._nc.publish.assert_not_called()
    mock_msg.ack.assert_called_once()


@pytest.mark.asyncio
async def test_worker_loop_processes_multiple_batches(nats_settings, mock_nats_connection):
    mock_nc, mock_js, mock_psub = mock_nats_connection

    def make_msg(job_id):
        req = ExecuteSnippetRequest(job_id=job_id, snippet="print('ok')", timeout_ms=5000, reply_to="test.reply")
        msg = Mock(spec=Msg)
        msg.data = req.model_dump_json().encode()
        msg.subject = "test.subject"
        msg.ack = AsyncMock()
        return msg

    mock_psub.fetch.side_effect = [
        [make_msg("batch-a")],
        [make_msg("batch-b")],
        asyncio.TimeoutError(),
    ]

    with patch("executor.nats_service.nats.connect", return_value=mock_nc):
        with patch("executor.nats_service.execute_snippet") as mock_execute:
            mock_execute.return_value = ExecuteSnippetResponse(exit_code=0, stdout="ok\n", stderr="")

            service = NatsService(nats_settings)
            await service.start()
            await asyncio.sleep(0.1)
            await service.stop()

            assert mock_execute.call_count >= 2


def test_load_nats_settings_defaults():
    env_vars = {
        "NATS_URL": "",
        "NATS_STREAM": "",
        "NATS_SUBJECT": "",
        "NATS_DURABLE": "",
        "NATS_ACK_WAIT": "",
        "NATS_MAX_DELIVER": "",
        "NATS_BATCH_SIZE": "",
    }
    with patch.dict(os.environ, env_vars, clear=False):
        for key in env_vars:
            os.environ.pop(key, None)
        settings = load_nats_settings()

    assert settings.url == "nats://localhost:4222"
    assert settings.stream == "execution_requests"
    assert settings.subject == "execution.requests"
    assert settings.durable == "execution-workers"
    assert settings.ack_wait_seconds == 10
    assert settings.max_deliver == 3
    assert settings.batch_size == 1


def test_load_nats_settings_from_env():
    env_vars = {
        "NATS_URL": "nats://custom-host:4222",
        "NATS_STREAM": "my_stream",
        "NATS_SUBJECT": "my.subject",
        "NATS_DURABLE": "my-durable",
        "NATS_ACK_WAIT": "30",
        "NATS_MAX_DELIVER": "5",
        "NATS_BATCH_SIZE": "10",
    }
    with patch.dict(os.environ, env_vars):
        settings = load_nats_settings()

    assert settings.url == "nats://custom-host:4222"
    assert settings.stream == "my_stream"
    assert settings.subject == "my.subject"
    assert settings.durable == "my-durable"
    assert settings.ack_wait_seconds == 30
    assert settings.max_deliver == 5
    assert settings.batch_size == 10
