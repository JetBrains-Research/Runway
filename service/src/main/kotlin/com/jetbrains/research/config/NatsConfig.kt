package com.jetbrains.research.config

import io.nats.client.Connection
import io.nats.client.JetStream
import io.nats.client.JetStreamManagement
import io.nats.client.Nats
import io.nats.client.Options
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration
import java.io.IOException
import java.time.Duration

@Configuration
class NatsConfig(
    private val executionProperties: ExecutionProperties,
) {
    @Bean(destroyMethod = "close")
    fun natsConnection(): Connection {
        val url = executionProperties.nats.url
        val options =
            Options
                .builder()
                .server(url)
                .maxReconnects(0)
                .connectionTimeout(Duration.ofSeconds(5))
                .build()
        return try {
            Nats.connect(options)
        } catch (e: IOException) {
            throw IllegalStateException(
                "Cannot connect to NATS at $url. " +
                    "Make sure a NATS server is running before starting the service. " +
                    "Quick start: docker run --rm -p 4222:4222 nats:latest -js",
                e,
            )
        }
    }

    @Bean
    fun jetStream(connection: Connection): JetStream = connection.jetStream()

    @Bean
    fun jetStreamManagement(connection: Connection): JetStreamManagement = connection.jetStreamManagement()
}
