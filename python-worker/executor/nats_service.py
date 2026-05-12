import asyncio
import contextlib
import logging
import os
from dataclasses import dataclass

import nats
from nats.aio.msg import Msg
from nats.errors import Error as NatsError
from nats.js.api import AckPolicy, ConsumerConfig, DeliverPolicy
from pydantic import ValidationError

from executor.execution import execute_snippet, execute_snippet_unsafe
from executor.models import ExecuteSnippetRequest, ExecuteSnippetResponse, ExecutionType

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NatsSettings:
    url: str
    stream: str
    subject: str
    durable: str
    ack_wait_seconds: int
    max_deliver: int
    batch_size: int


def load_nats_settings() -> NatsSettings:
    return NatsSettings(
        url=os.getenv("NATS_URL", "nats://localhost:4222"),
        stream=os.getenv("NATS_STREAM", "execution_requests"),
        subject=os.getenv("NATS_SUBJECT", "execution.requests"),
        durable=os.getenv("NATS_DURABLE", "execution-workers"),
        ack_wait_seconds=int(os.getenv("NATS_ACK_WAIT", "10")),
        max_deliver=int(os.getenv("NATS_MAX_DELIVER", "3")),
        batch_size=int(os.getenv("NATS_BATCH_SIZE", "1")),
    )


def _error_response(message: str) -> ExecuteSnippetResponse:
    return ExecuteSnippetResponse(
        exit_code=1,
        stdout="",
        stderr=message,
    )


class NatsService:
    def __init__(self, settings: NatsSettings):
        self._settings = settings
        self._nc = None
        self._js = None
        self._psub = None
        self._running = False

    async def start(self) -> None:
        logger.debug("Connecting to NATS at %s", self._settings.url)
        self._nc = await nats.connect(servers=[self._settings.url])
        self._js = self._nc.jetstream()
        logger.debug("Connected to NATS, initializing JetStream")

        config = ConsumerConfig(
            durable_name=self._settings.durable,
            deliver_policy=DeliverPolicy.ALL,
            ack_policy=AckPolicy.EXPLICIT,
            ack_wait=self._settings.ack_wait_seconds,
            max_deliver=self._settings.max_deliver,
            filter_subject=self._settings.subject,
        )

        try:
            await self._js.add_consumer(self._settings.stream, config)
            logger.info(
                "Consumer '%s' ready for stream '%s'",
                self._settings.durable,
                self._settings.stream,
            )
        except NatsError as exc:
            logger.info("Consumer exists or creation attempted: %s", exc)

        self._psub = await self._js.pull_subscribe(
            self._settings.subject,
            durable=self._settings.durable,
            stream=self._settings.stream,
        )

        logger.info(
            "NATS pull subscription active: %s (stream: %s, durable: %s, batch: %d)",
            self._settings.subject,
            self._settings.stream,
            self._settings.durable,
            self._settings.batch_size,
        )

        self._running = True
        asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        self._running = False
        if self._psub:
            with contextlib.suppress(NatsError):
                await self._psub.unsubscribe()
        if self._nc is not None:
            await self._nc.drain()
            await self._nc.close()

    async def _worker_loop(self) -> None:
        while self._running:
            try:
                logger.debug("Fetching batch of %d messages", self._settings.batch_size)
                messages = await self._psub.fetch(
                    batch=self._settings.batch_size,
                    timeout=30,
                )
                logger.debug("Received %d messages", len(messages))

                await asyncio.gather(
                    *[self._handle_message(msg) for msg in messages],
                    return_exceptions=True,
                )

            except TimeoutError:
                logger.debug("Fetch timeout, retrying")
                continue
            except NatsError:
                logger.exception("Error in worker loop")
                await asyncio.sleep(1)

    async def _handle_message(self, msg: Msg) -> None:
        reply_to = None
        try:
            logger.debug("Processing message on %s", msg.subject)
            request = ExecuteSnippetRequest.model_validate_json(msg.data)
            reply_to = request.reply_to
            logger.debug(
                "Parsed request: execution_type=%s, snippet_length=%d",
                request.execution_type,
                len(request.snippet),
            )

            match request.execution_type:
                case ExecutionType.UNSAFE:
                    logger.debug("Executing unsafe snippet")
                    response = await execute_snippet_unsafe(request)
                case ExecutionType.SAFE:
                    logger.debug("Executing safe snippet")
                    response = await execute_snippet(request)

            logger.debug(
                "Execution complete: exit_code=%d, stdout_length=%d, stderr_length=%d",
                response.exit_code,
                len(response.stdout),
                len(response.stderr),
            )

        except ValidationError as exc:
            logger.warning("Validation error: %s", exc)
            response = _error_response(f"Invalid request: {exc}")
        except Exception as exc:
            logger.exception("Unhandled error processing message on %s", msg.subject)
            response = _error_response(f"Execution error: {type(exc).__name__}: {str(exc)}")

        await self._respond(msg, response, reply_to)
        await self._ack(msg)

    async def _respond(self, msg: Msg, response: ExecuteSnippetResponse, reply_to: str | None) -> None:
        if not reply_to:
            logger.warning("No reply_to subject for message on %s", msg.subject)
            return
        payload = response.model_dump_json(by_alias=True).encode("utf-8")
        logger.debug("Sending response to %s (payload_size=%d bytes)", reply_to, len(payload))
        try:
            await self._nc.publish(reply_to, payload)
            logger.debug("Response sent successfully")
        except NatsError:
            logger.exception("Failed to respond to message on %s", msg.subject)

    @staticmethod
    async def _ack(msg: Msg) -> None:
        try:
            logger.debug("Acknowledging message on %s", msg.subject)
            await msg.ack()
            logger.debug("Message acknowledged successfully")
        except NatsError:
            logger.exception("Failed to ack message on %s", msg.subject)
