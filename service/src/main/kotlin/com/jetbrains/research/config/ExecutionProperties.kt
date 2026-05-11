package com.jetbrains.research.config

import org.springframework.boot.context.properties.ConfigurationProperties

@ConfigurationProperties(prefix = "service")
data class ExecutionProperties(
    val timeout: Long = 30,
    val nats: NatsProperties = NatsProperties(),
) {
    data class NatsProperties(
        val url: String = "nats://localhost:4222",
        val stream: String = "execution_requests",
        val subject: String = "execution.requests",
        /** Auto-creates the JetStream stream on startup if absent. */
        val createStream: Boolean = true,
        val dlqMaxBytes: Long = 5L * 1024 * 1024 * 1024,
    )
}
