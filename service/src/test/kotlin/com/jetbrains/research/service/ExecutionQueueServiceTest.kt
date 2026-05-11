package com.jetbrains.research.service

import com.fasterxml.jackson.databind.ObjectMapper
import com.fasterxml.jackson.module.kotlin.jacksonObjectMapper
import com.jetbrains.research.config.ExecutionProperties
import com.jetbrains.research.config.ExecutionQueueMetrics
import com.jetbrains.research.model.DlqEntry
import com.jetbrains.research.model.ExecutionRequest
import com.jetbrains.research.model.ExecutionResponse
import com.jetbrains.research.model.ExecutionTaskMessage
import com.jetbrains.research.model.ExecutionType
import io.nats.client.Connection
import io.nats.client.Dispatcher
import io.nats.client.JetStream
import io.nats.client.JetStreamManagement
import io.nats.client.Message
import io.nats.client.MessageHandler
import io.nats.client.api.MessageInfo
import io.nats.client.api.PublishAck
import io.nats.client.api.StreamInfo
import kotlinx.coroutines.runBlocking
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test
import org.mockito.ArgumentCaptor
import org.mockito.Captor
import org.mockito.Mock
import org.mockito.MockitoAnnotations
import org.mockito.kotlin.any
import org.mockito.kotlin.mock
import org.mockito.kotlin.never
import org.mockito.kotlin.times
import org.mockito.kotlin.verify
import org.mockito.kotlin.whenever
import java.util.concurrent.CompletableFuture
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

class ExecutionQueueServiceTest {
    @Mock
    private lateinit var natsConnection: Connection

    @Mock
    private lateinit var jetStream: JetStream

    @Mock
    private lateinit var jetStreamManagement: JetStreamManagement

    @Mock
    private lateinit var dispatcher: Dispatcher

    @Mock
    private lateinit var streamInfo: StreamInfo

    @Mock
    private lateinit var metrics: ExecutionQueueMetrics

    @Captor
    private lateinit var messageCaptor: ArgumentCaptor<Message>

    private lateinit var objectMapper: ObjectMapper
    private lateinit var executionProperties: ExecutionProperties
    private lateinit var service: ExecutionQueueService

    @BeforeEach
    fun setUp() {
        MockitoAnnotations.openMocks(this)
        objectMapper = jacksonObjectMapper()
        executionProperties =
            ExecutionProperties(
                timeout = 1,
                nats =
                    ExecutionProperties.NatsProperties(
                        url = "nats://localhost:4222",
                        stream = "test_stream",
                        subject = "test.subject",
                        createStream = true,
                    ),
            )
        service =
            ExecutionQueueService(
                objectMapper,
                executionProperties,
                natsConnection,
                jetStream,
                jetStreamManagement,
                metrics,
            )
    }

    @Test
    fun `start should ensure stream exists when createStream is true`() {
        whenever(jetStreamManagement.getStreamInfo(any())).thenReturn(streamInfo)

        service.start()

        verify(jetStreamManagement).getStreamInfo("test_stream")
    }

    @Test
    fun `start should create stream when it does not exist`() {
        whenever(jetStreamManagement.getStreamInfo(any())).thenThrow(RuntimeException("Stream not found"))

        service.start()

        verify(jetStreamManagement).getStreamInfo("test_stream")
        verify(jetStreamManagement).getStreamInfo("test_stream_dlq")
        verify(jetStreamManagement, times(2)).addStream(any())
    }

    @Test
    fun `request should successfully publish message and receive response`() =
        runBlocking {
            val jobId = "test-job-123"
            val snippet = "print('hello')"
            val timeoutMs = 5000
            val stdin = "input"
            val executionType = ExecutionType.SAFE
            val inbox = "inbox.test.123"
            val expectedResponse = ExecutionResponse(0, "hello", "", 100)

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, buildReplyMessage(inbox, expectedResponse))
            stubPublishAsyncSuccess()

            val result = service.request(jobId, snippet, timeoutMs, stdin, executionType)

            verify(natsConnection).createInbox()
            verify(natsConnection).createDispatcher(any())
            verify(jetStream).publishAsync(any<Message>())
            verify(dispatcher).unsubscribe(inbox)
            verify(natsConnection).closeDispatcher(dispatcher)

            assertEquals(0, result.exitCode)
            assertEquals("hello", result.stdout)
            assertEquals("", result.stderr)
            assertEquals(100, result.executionTimeMs)
        }

    @Test
    fun `request should publish correct message format`() =
        runBlocking {
            val jobId = "test-job-456"
            val snippet = "print('test')"
            val timeoutMs = 10000
            val stdin = null
            val executionType = ExecutionType.UNSAFE
            val inbox = "inbox.test.456"
            val expectedResponse = ExecutionResponse(0, "ok", "", 10)

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, buildReplyMessage(inbox, expectedResponse))
            stubPublishAsyncSuccess()

            messageCaptor = ArgumentCaptor.forClass(Message::class.java)

            service.request(jobId, snippet, timeoutMs, stdin, executionType)

            verify(jetStream).publishAsync(messageCaptor.capture())
            val publishedMessage = messageCaptor.value

            assertEquals("test.subject", publishedMessage.subject)

            val task = objectMapper.readValue(publishedMessage.data, ExecutionTaskMessage::class.java)
            assertEquals(jobId, task.jobId)
            assertEquals(snippet, task.snippet)
            assertEquals(timeoutMs, task.timeoutMs)
            assertEquals(stdin, task.stdin)
            assertEquals(executionType, task.executionType)
            assertEquals(inbox, task.replyTo)
        }

    @Test
    fun `request should handle timeout and return error response`() =
        runBlocking {
            val jobId = "timeout-job"
            val snippet = "import time; time.sleep(100)"
            val inbox = "inbox.timeout"

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, replyMessage = null)
            stubPublishAsyncSuccess()

            val result = service.request(jobId, snippet, 5000, null, ExecutionType.SAFE)

            verify(dispatcher).unsubscribe(inbox)
            assertEquals(1, result.exitCode)
            assertEquals("", result.stdout)
            assertEquals("Timed out waiting for execution response, timeout value: 1 seconds", result.stderr)
        }

    @Test
    fun `request should publish to DLQ on timeout`() =
        runBlocking {
            val jobId = "timeout-dlq-job"
            val inbox = "inbox.timeout.dlq"

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, replyMessage = null)
            stubPublishAsyncSuccess()

            service.request(jobId, "print()", 5000, null, ExecutionType.SAFE)

            val captor = ArgumentCaptor.forClass(Message::class.java)
            verify(jetStream, times(2)).publishAsync(captor.capture())
            assertEquals("test.subject.dlq", captor.allValues[1].subject)
        }

    @Test
    fun `request should handle publish exception and return error response`() =
        runBlocking {
            val jobId = "error-job"
            val snippet = "print('test')"
            val inbox = "inbox.error"

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, replyMessage = null)
            whenever(jetStream.publishAsync(any<Message>())).thenReturn(failedFuture(RuntimeException("Connection failed")))

            val result = service.request(jobId, snippet, 5000, null, ExecutionType.SAFE)

            verify(dispatcher).unsubscribe(inbox)
            assertEquals(1, result.exitCode)
            assertEquals("", result.stdout)
            assertTrue(result.stderr.startsWith("Service error:"))
            assertTrue(result.stderr.contains("Connection failed"))
        }

    @Test
    fun `request should publish to DLQ on error`() =
        runBlocking {
            val jobId = "error-dlq-job"
            val inbox = "inbox.error.dlq"

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, replyMessage = null)
            // First call (main message) fails; second call (DLQ) also fails but is swallowed
            whenever(jetStream.publishAsync(any<Message>())).thenReturn(failedFuture(RuntimeException("Connection failed")))

            service.request(jobId, "print()", 5000, null, ExecutionType.SAFE)

            val captor = ArgumentCaptor.forClass(Message::class.java)
            verify(jetStream, times(2)).publishAsync(captor.capture())
            assertEquals("test.subject.dlq", captor.allValues[1].subject)
        }

    @Test
    fun `request should handle serialization exception and return error response`() =
        runBlocking {
            val badObjectMapper = mock<ObjectMapper>()
            val badService =
                ExecutionQueueService(
                    badObjectMapper,
                    executionProperties,
                    natsConnection,
                    jetStream,
                    jetStreamManagement,
                    metrics,
                )

            val jobId = "serialize-error-job"
            val snippet = "print('test')"
            val inbox = "inbox.serialize.error"

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, replyMessage = null)
            whenever(badObjectMapper.writeValueAsBytes(any())).thenThrow(RuntimeException("Serialization error"))

            val result = badService.request(jobId, snippet, 5000, null, ExecutionType.SAFE)

            verify(dispatcher).unsubscribe(inbox)
            assertEquals(1, result.exitCode)
            assertEquals("", result.stdout)
            assertTrue(result.stderr.startsWith("Service error:"))
            assertTrue(result.stderr.contains("Serialization error"))
        }

    @Test
    fun `request should handle deserialization exception and return error response`() =
        runBlocking {
            val jobId = "deserialize-error-job"
            val snippet = "print('test')"
            val inbox = "inbox.deserialize.error"

            whenever(natsConnection.createInbox()).thenReturn(inbox)

            val replyMessage = mock<Message>()
            whenever(replyMessage.subject).thenReturn(inbox)
            whenever(replyMessage.data).thenReturn("invalid json".toByteArray())
            stubDispatcher(inbox, replyMessage)
            stubPublishAsyncSuccess()

            val result = service.request(jobId, snippet, 5000, null, ExecutionType.SAFE)

            verify(dispatcher).unsubscribe(inbox)
            assertEquals(1, result.exitCode)
            assertEquals("", result.stdout)
            assertTrue(result.stderr.contains("Service error:"))
        }

    @Test
    fun `request should unsubscribe even when unsubscribe fails`(): Unit =
        runBlocking {
            val jobId = "unsubscribe-error-job"
            val snippet = "print('test')"
            val inbox = "inbox.unsubscribe.error"
            val expectedResponse = ExecutionResponse(0, "ok", "", 10)

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, buildReplyMessage(inbox, expectedResponse))
            stubPublishAsyncSuccess()
            whenever(dispatcher.unsubscribe(inbox)).thenThrow(RuntimeException("Unsubscribe failed"))

            val result = service.request(jobId, snippet, 5000, null, ExecutionType.SAFE)

            verify(dispatcher).unsubscribe(inbox)
            assertNotNull(result)
        }

    @Test
    fun `ensureStream should not create stream when createStream is false`() {
        val propertiesWithoutCreate =
            ExecutionProperties(
                timeout = 1,
                nats = ExecutionProperties.NatsProperties(createStream = false),
            )
        val serviceWithoutCreate =
            ExecutionQueueService(
                objectMapper,
                propertiesWithoutCreate,
                natsConnection,
                jetStream,
                jetStreamManagement,
                metrics,
            )

        serviceWithoutCreate.start()

        verify(jetStreamManagement, never()).getStreamInfo(any())
        verify(jetStreamManagement, never()).addStream(any())
    }

    @Test
    fun `request should handle empty stdin`(): Unit =
        runBlocking {
            val jobId = "empty-stdin-job"
            val snippet = "x = input(); print(x)"
            val stdin = ""
            val inbox = "inbox.empty.stdin"
            val expectedResponse = ExecutionResponse(0, "", "", 50)

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, buildReplyMessage(inbox, expectedResponse))
            stubPublishAsyncSuccess()

            val result = service.request(jobId, snippet, 5000, stdin, ExecutionType.SAFE)

            assertEquals(0, result.exitCode)
            verify(dispatcher).unsubscribe(inbox)
        }

    @Test
    fun `request should handle response without executionTimeMs`() =
        runBlocking {
            val jobId = "no-time-job"
            val snippet = "print('test')"
            val inbox = "inbox.no.time"
            val expectedResponse = ExecutionResponse(0, "test", "")

            whenever(natsConnection.createInbox()).thenReturn(inbox)
            stubDispatcher(inbox, buildReplyMessage(inbox, expectedResponse))
            stubPublishAsyncSuccess()

            val result = service.request(jobId, snippet, 5000, null, ExecutionType.SAFE)

            assertEquals(0, result.exitCode)
            assertEquals("test", result.stdout)
            assertEquals(null, result.executionTimeMs)
        }

    @Test
    fun `stop should log message`() {
        service.stop()
    }

    @Test
    fun `fetchAndRemoveDlqMessages should return and delete messages`(): Unit =
        runBlocking {
            val entry =
                DlqEntry(
                    "job1",
                    "timeout after 1 seconds",
                    ExecutionRequest("print()", 5000, null, ExecutionType.SAFE),
                )
            val msgInfo = mock<MessageInfo>()
            whenever(msgInfo.seq).thenReturn(1L)
            whenever(msgInfo.data).thenReturn(objectMapper.writeValueAsBytes(entry))
            whenever(jetStreamManagement.getFirstMessage("test_stream_dlq", "test.subject.dlq"))
                .thenReturn(msgInfo)
                .thenThrow(RuntimeException("No messages"))

            val result = service.fetchAndRemoveDlqMessages(10)

            assertEquals(1, result.size)
            assertEquals("job1", result[0].jobId)
            assertEquals("timeout after 1 seconds", result[0].reason)
            verify(jetStreamManagement).deleteMessage("test_stream_dlq", 1L)
        }

    @Test
    fun `fetchAndRemoveDlqMessages should delete and skip malformed messages`(): Unit =
        runBlocking {
            val validEntry =
                DlqEntry("job2", "timeout", ExecutionRequest("print()", 5000, null, ExecutionType.SAFE))

            val malformedInfo = mock<MessageInfo>()
            whenever(malformedInfo.seq).thenReturn(1L)
            whenever(malformedInfo.data).thenReturn("not valid json".toByteArray())

            val validInfo = mock<MessageInfo>()
            whenever(validInfo.seq).thenReturn(2L)
            whenever(validInfo.data).thenReturn(objectMapper.writeValueAsBytes(validEntry))

            whenever(jetStreamManagement.getFirstMessage("test_stream_dlq", "test.subject.dlq"))
                .thenReturn(malformedInfo)
                .thenReturn(validInfo)
                .thenThrow(RuntimeException("No messages"))

            val result = service.fetchAndRemoveDlqMessages(10)

            assertEquals(1, result.size)
            assertEquals("job2", result[0].jobId)
            verify(jetStreamManagement).deleteMessage("test_stream_dlq", 1L)
            verify(jetStreamManagement).deleteMessage("test_stream_dlq", 2L)
        }

    @Test
    fun `fetchAndRemoveDlqMessages should return empty list when stream is empty`(): Unit =
        runBlocking {
            whenever(jetStreamManagement.getFirstMessage("test_stream_dlq", "test.subject.dlq"))
                .thenThrow(RuntimeException("No messages"))

            val result = service.fetchAndRemoveDlqMessages(10)

            assertEquals(0, result.size)
            verify(jetStreamManagement, never()).deleteMessage(any(), any())
        }

    @Test
    fun `purgeDlq should purge the stream`(): Unit =
        runBlocking {
            whenever(jetStreamManagement.getStreamInfo("test_stream_dlq")).thenReturn(streamInfo)

            service.purgeDlq()

            verify(jetStreamManagement).purgeStream("test_stream_dlq")
        }

    @Test
    fun `purgeDlq should skip purge when stream does not exist`(): Unit =
        runBlocking {
            whenever(jetStreamManagement.getStreamInfo("test_stream_dlq"))
                .thenThrow(RuntimeException("Stream not found"))

            service.purgeDlq()

            verify(jetStreamManagement, never()).purgeStream(any())
        }

    private fun stubDispatcher(
        inbox: String,
        replyMessage: Message?,
    ) {
        whenever(natsConnection.createDispatcher(any())).thenAnswer { invocation ->
            val handler = invocation.arguments[0] as MessageHandler
            replyMessage?.let { handler.onMessage(it) }
            dispatcher
        }
        whenever(dispatcher.subscribe(inbox)).thenReturn(dispatcher)
        whenever(dispatcher.unsubscribe(inbox, 1)).thenReturn(dispatcher)
        whenever(dispatcher.unsubscribe(inbox)).thenReturn(dispatcher)
    }

    private fun stubPublishAsyncSuccess() {
        whenever(jetStream.publishAsync(any<Message>()))
            .thenReturn(CompletableFuture.completedFuture(mock<PublishAck>()))
    }

    private fun buildReplyMessage(
        inbox: String,
        response: ExecutionResponse,
    ): Message {
        val replyMessage = mock<Message>()
        whenever(replyMessage.subject).thenReturn(inbox)
        whenever(replyMessage.data).thenReturn(objectMapper.writeValueAsBytes(response))
        return replyMessage
    }

    private fun <T> failedFuture(ex: Throwable): CompletableFuture<T> = CompletableFuture<T>().apply { completeExceptionally(ex) }
}
