package com.jetbrains.research.service

import com.jetbrains.research.model.BatchExecutionResponse
import com.jetbrains.research.model.ExecutionRequest
import com.jetbrains.research.model.ExecutionResponse
import com.jetbrains.research.model.ExecutionType
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withTimeout
import org.slf4j.LoggerFactory
import org.springframework.stereotype.Service
import java.util.UUID
import kotlin.time.Duration.Companion.milliseconds

@Service
class ExecutionService(
    private val executionQueueService: ExecutionQueueService,
) {
    private val logger = LoggerFactory.getLogger(ExecutionService::class.java)

    suspend fun executeSnippet(
        snippet: String,
        timeoutMs: Int,
        stdin: String?,
        executionType: ExecutionType,
    ): ExecutionResponse {
        val jobId = UUID.randomUUID().toString()

        logger.info("Submitting ${executionType.name.lowercase()} execution request with jobId: $jobId")

        return try {
            executionQueueService.request(
                jobId = jobId,
                snippet = snippet,
                timeoutMs = timeoutMs,
                stdin = stdin,
                executionType = executionType,
            )
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            logger.error("Failed to execute ${executionType.name.lowercase()} snippet for jobId: $jobId", e)
            ExecutionResponse(1, "", "Service error: ${e.message}")
        }
    }

    /**
     * Dispatches all requests in parallel. [batchTimeoutMs] is a hard outer limit per request;
     * timed-out slots return an error response rather than failing the whole batch.
     * @throws IllegalArgumentException if [requests] is empty or [batchTimeoutMs] is not positive
     */
    suspend fun executeBatch(
        requests: List<ExecutionRequest>,
        batchTimeoutMs: Int,
    ): BatchExecutionResponse {
        require(requests.isNotEmpty()) { "Batch requests list cannot be empty" }
        require(batchTimeoutMs > 0) { "Batch timeout must be greater than 0, got: $batchTimeoutMs" }

        logger.info("Submitting batch execution request with ${requests.size} requests, batchTimeoutMs: ${batchTimeoutMs}ms")

        val responses =
            coroutineScope {
                requests
                    .map { request ->
                        async {
                            try {
                                withTimeout(batchTimeoutMs.toLong().milliseconds) {
                                    executeSnippet(
                                        snippet = request.snippet,
                                        timeoutMs = request.timeoutMs,
                                        stdin = request.stdin,
                                        executionType = request.executionType,
                                    )
                                }
                            } catch (_: TimeoutCancellationException) {
                                logger.warn("Request timed out after ${batchTimeoutMs}ms in batch")
                                ExecutionResponse(
                                    exitCode = 1,
                                    stdout = "",
                                    stderr = "Batch timeout: execution did not complete within ${batchTimeoutMs}ms",
                                )
                            }
                        }
                    }.awaitAll()
            }

        return BatchExecutionResponse(responses)
    }
}
