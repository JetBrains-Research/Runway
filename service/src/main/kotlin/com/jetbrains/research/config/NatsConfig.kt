package com.jetbrains.research.config

import io.nats.client.Connection
import io.nats.client.JetStream
import io.nats.client.JetStreamManagement
import io.nats.client.Nats
import io.nats.client.Options
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration

@Configuration
class NatsConfig(
    private val executionProperties: ExecutionProperties,
) {
    @Bean(destroyMethod = "close")
    fun natsConnection(): Connection {
        val options =
            Options
                .builder()
                .server(executionProperties.nats.url)
                .build()
        return Nats.connect(options)
    }

    @Bean
    fun jetStream(connection: Connection): JetStream = connection.jetStream()

    @Bean
    fun jetStreamManagement(connection: Connection): JetStreamManagement = connection.jetStreamManagement()
}
