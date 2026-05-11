package com.jetbrains.research.service

import com.fasterxml.jackson.databind.ObjectMapper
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
import io.nats.client.api.RetentionPolicy
import io.nats.client.api.StorageType
import io.nats.client.api.StreamConfiguration
import io.nats.client.impl.NatsMessage
import jakarta.annotation.PostConstruct
import jakarta.annotation.PreDestroy
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.future.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.slf4j.LoggerFactory
import org.springframework.stereotype.Service
import java.time.Duration
import kotlin.time.Duration.Companion.milliseconds

/**
 * Service for submitting execution requests to NATS JetStream and waiting for responses.
 */
@Service
class ExecutionQueueService(
    private val objectMapper: ObjectMapper,
    private val executionProperties: ExecutionProperties,
    private val natsConnection: Connection,
    private val jetStream: JetStream,
    private val jetStreamManagement: JetStreamManagement,
    private val metrics: ExecutionQueueMetrics,
) {
    private val logger = LoggerFactory.getLogger(ExecutionQueueService::class.java)
    private val natsProperties = executionProperties.nats
    private val dlqStream = "${natsProperties.stream}_dlq"
    private val dlqSubject = "${natsProperties.subject}.dlq"

    @PostConstruct
    fun start() {
        ensureStream()
        logger.info("ExecutionQueueService initialized")
    }

    @PreDestroy
    fun stop() {
        logger.info("ExecutionQueueService shutting down")
    }

    /**
     * Publishes the task to NATS JetStream and awaits a reply on a per-request inbox.
     * On timeout or error the task is routed to the DLQ and an error [ExecutionResponse] is returned — never throws.
     */
    suspend fun request(
        jobId: String,
        snippet: String,
        timeoutMs: Int,
        stdin: String?,
        executionType: ExecutionType,
    ): ExecutionResponse {
        metrics.incrementRequests()
        val startTime = System.nanoTime()

        val inbox = natsConnection.createInbox()
        val responseDeferred = CompletableDeferred<ByteArray>()
        val task =
            ExecutionTaskMessage(
                jobId = jobId,
                snippet = snippet,
                timeoutMs = timeoutMs,
                stdin = stdin,
                executionType = executionType,
                replyTo = inbox,
            )
        val snippetPreview = snippet.take(200)
        val stdinPreview = stdin?.take(200) ?: "null"
        logger.trace("Sending ${executionType.toValue()} execution request for job: $jobId\nsnippet: $snippetPreview\nstdin: $stdinPreview")
        logger.trace("Reply should be received in $inbox")
        val dispatcher = createReplyDispatcher(inbox, responseDeferred)
        val configTimeoutMs = Duration.ofSeconds(executionProperties.timeout).toMillis()

        return try {
            val message =
                NatsMessage
                    .builder()
                    .subject(natsProperties.subject)
                    .data(objectMapper.writeValueAsBytes(task))
                    .build()
            withTimeout(configTimeoutMs.milliseconds) {
                jetStream.publishAsync(message).await()
            }

            val replyData =
                withTimeout(configTimeoutMs.milliseconds) {
                    responseDeferred.await()
                }
            val response = objectMapper.readValue(replyData, ExecutionResponse::class.java)
            logger.trace("Received response for job: $jobId")
            response
        } catch (_: TimeoutCancellationException) {
            metrics.incrementFailures()
            logger.warn("Timed out waiting for response for job: $jobId, timeout value: ${executionProperties.timeout} seconds")
            publishToDlq(task, "timeout after ${executionProperties.timeout} seconds")
            ExecutionResponse(
                1,
                "",
                "Timed out waiting for execution response, timeout value: ${executionProperties.timeout} seconds",
            )
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            metrics.incrementFailures()
            logger.error("Failed to send execution request for job: $jobId", e)
            val errorType = e::class.simpleName ?: e.javaClass.simpleName
            val errorMessage = e.message ?: "(no message)"
            publishToDlq(task, "$errorType: $errorMessage")
            ExecutionResponse(1, "", "Service error: $errorType: $errorMessage")
        } finally {
            metrics.recordDuration(startTime)
            try {
                responseDeferred.cancel()
                dispatcher.unsubscribe(inbox)
                natsConnection.closeDispatcher(dispatcher)
            } catch (_: Exception) {
                logger.debug("Failed to close reply dispatcher for inbox $inbox for job: $jobId")
            }
        }
    }

    private fun createReplyDispatcher(
        inbox: String,
        responseDeferred: CompletableDeferred<ByteArray>,
    ): Dispatcher {
        val dispatcher =
            natsConnection.createDispatcher { message ->
                if (message.subject != inbox) {
                    return@createDispatcher
                }
                responseDeferred.complete(message.data)
            }
        dispatcher.subscribe(inbox)
        dispatcher.unsubscribe(inbox, 1)
        return dispatcher
    }

    private suspend fun publishToDlq(
        task: ExecutionTaskMessage,
        reason: String,
    ) {
        try {
            val entry =
                DlqEntry(
                    jobId = task.jobId,
                    reason = reason,
                    request =
                        ExecutionRequest(
                            snippet = task.snippet,
                            timeoutMs = task.timeoutMs,
                            stdin = task.stdin,
                            executionType = task.executionType,
                        ),
                )
            val message =
                NatsMessage
                    .builder()
                    .subject(dlqSubject)
                    .data(objectMapper.writeValueAsBytes(entry))
                    .build()
            jetStream.publishAsync(message).await()
            logger.info("Published job ${task.jobId} to DLQ '$dlqStream', reason: $reason")
        } catch (e: Exception) {
            logger.error("Failed to publish job ${task.jobId} to DLQ '$dlqStream'", e)
        }
    }

    private fun ensureStream() {
        if (!natsProperties.createStream) {
            return
        }
        ensureStreamExists(
            natsProperties.stream,
            StreamConfiguration
                .builder()
                .name(natsProperties.stream)
                .maxAge(Duration.ofSeconds(executionProperties.timeout)) // Messages older than the execution timeout are discarded
                .duplicateWindow(
                    Duration
                        .ofSeconds(executionProperties.timeout)
                        .multipliedBy(95) // Use 95% of the timeout to stay safely within the maxAge window,
                        .dividedBy(100) // ensuring duplicates are caught before messages can expire
                        .coerceAtLeast(Duration.ZERO), // Guard against a zero or negative duration if timeout is very small
                ).subjects(natsProperties.subject) // Only messages on this subject are stored in the stream
                .retentionPolicy(RetentionPolicy.WorkQueue) // Since we use the worker pattern, this is the only viable option
                .storageType(StorageType.Memory) // Our tasks are transient and short-lived, so memory is generally better
                .build(),
        )
        ensureStreamExists(
            dlqStream,
            StreamConfiguration
                .builder()
                .name(dlqStream)
                .subjects(dlqSubject)
                .maxBytes(natsProperties.dlqMaxBytes)
                .retentionPolicy(RetentionPolicy.Limits)
                .storageType(StorageType.File) // DLQ messages are persisted to disk for durability
                .build(),
        )
    }

    suspend fun fetchAndRemoveDlqMessages(limit: Int): List<DlqEntry> =
        withContext(Dispatchers.IO) {
            val results = mutableListOf<DlqEntry>()
            var remaining = limit
            while (remaining-- > 0) {
                val msgInfo =
                    try {
                        jetStreamManagement.getFirstMessage(dlqStream, dlqSubject)
                    } catch (_: Exception) {
                        break
                    }
                val entry =
                    try {
                        objectMapper.readValue(msgInfo.data, DlqEntry::class.java)
                    } catch (e: Exception) {
                        logger.warn(
                            "Failed to deserialize DLQ message seq={} from stream '{}', deleting malformed entry",
                            msgInfo.seq,
                            dlqStream,
                            e,
                        )
                        try {
                            jetStreamManagement.deleteMessage(dlqStream, msgInfo.seq)
                        } catch (ex: Exception) {
                            logger.error(
                                "Failed to delete malformed DLQ message seq={} from stream '{}'",
                                msgInfo.seq,
                                dlqStream,
                                ex,
                            )
                        }
                        continue
                    }
                try {
                    jetStreamManagement.deleteMessage(dlqStream, msgInfo.seq)
                    results.add(entry)
                } catch (e: Exception) {
                    logger.error("Failed to delete DLQ message seq={} from stream '{}'", msgInfo.seq, dlqStream, e)
                }
            }
            results
        }

    suspend fun purgeDlq() =
        withContext(Dispatchers.IO) {
            try {
                jetStreamManagement.getStreamInfo(dlqStream)
            } catch (_: Exception) {
                logger.info("DLQ stream '$dlqStream' not found, skipping purge")
                return@withContext
            }
            jetStreamManagement.purgeStream(dlqStream)
            logger.info("Purged DLQ stream '$dlqStream'")
        }

    private fun ensureStreamExists(
        name: String,
        config: StreamConfiguration,
    ) {
        try {
            jetStreamManagement.getStreamInfo(name)
            return
        } catch (_: Exception) {
            logger.info("JetStream stream '$name' not found, creating")
        }
        try {
            jetStreamManagement.addStream(config)
            logger.info("Created JetStream stream '$name'")
        } catch (e: Exception) {
            logger.error("Failed to create JetStream stream '$name'", e)
            throw e
        }
    }
}
