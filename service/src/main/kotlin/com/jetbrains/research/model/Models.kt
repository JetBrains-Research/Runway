package com.jetbrains.research.model

import com.fasterxml.jackson.annotation.JsonCreator
import com.fasterxml.jackson.annotation.JsonValue

enum class ExecutionType {
    SAFE,
    UNSAFE,
    ;

    @JsonValue
    fun toValue(): String = name.lowercase()

    companion object {
        @JvmStatic
        @JsonCreator
        fun fromString(value: String): ExecutionType =
            entries.firstOrNull { it.name.equals(value, ignoreCase = true) }
                ?: throw IllegalArgumentException("Invalid execution type: $value. Must be SAFE or UNSAFE")
    }
}

data class ExecutionRequest(
    val snippet: String,
    val timeoutMs: Int = 5000,
    val stdin: String? = null,
    val executionType: ExecutionType = ExecutionType.SAFE,
)

data class DlqEntry(
    val jobId: String,
    /** Why the request was routed to the DLQ (e.g. "timeout after 15 seconds"). */
    val reason: String,
    val request: ExecutionRequest,
)

data class ExecutionResponse(
    val exitCode: Int,
    val stdout: String,
    val stderr: String,
    val executionTimeMs: Long? = null,
)

data class BatchExecutionRequest(
    val requests: List<ExecutionRequest>,
    val batchTimeoutMs: Int = 30000,
)

data class BatchExecutionResponse(
    val responses: List<ExecutionResponse>,
)

/** Internal wire message dispatched to workers via NATS JetStream. */
data class ExecutionTaskMessage(
    val jobId: String,
    val snippet: String,
    val timeoutMs: Int,
    val stdin: String?,
    val executionType: ExecutionType = ExecutionType.SAFE,
    /** Per-request NATS inbox where the worker reply is expected. */
    val replyTo: String,
)
