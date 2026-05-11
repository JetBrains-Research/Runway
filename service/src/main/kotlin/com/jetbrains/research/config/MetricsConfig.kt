package com.jetbrains.research.config

import io.micrometer.core.instrument.Counter
import io.micrometer.core.instrument.MeterRegistry
import io.micrometer.core.instrument.Timer
import io.micrometer.core.instrument.binder.MeterBinder
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

@Configuration
class MetricsConfig {
    @Bean
    fun inFlightRequestsCounter(): InFlightRequestsCounter = InFlightRequestsCounter()

    @Bean
    fun inFlightRequestsMeterBinder(counter: InFlightRequestsCounter): MeterBinder =
        MeterBinder { registry: MeterRegistry ->
            registry.gauge("execution.requests.in_flight", counter) { it.get().toDouble() }
        }

    @Bean
    fun executionQueueMetrics(registry: MeterRegistry): ExecutionQueueMetrics = ExecutionQueueMetrics(registry)
}

class ExecutionQueueMetrics(
    registry: MeterRegistry,
) {
    private val requestsCounter = registry.counter("execution.queue.requests.total")
    private val failuresCounter =
        Counter
            .builder("execution.queue.failures.total")
            .description("Number of execution requests that failed due to service errors (timeout, NATS errors, etc.)")
            .register(registry)
    private val requestTimer =
        Timer
            .builder("execution.queue.request.duration")
            .description("Time taken to process execution requests")
            .publishPercentiles(0.5, 0.95, 0.99)
            .register(registry)

    fun incrementRequests() = requestsCounter.increment()

    fun incrementFailures() = failuresCounter.increment()

    fun recordDuration(startTimeNanos: Long) = requestTimer.record(System.nanoTime() - startTimeNanos, TimeUnit.NANOSECONDS)
}

class InFlightRequestsCounter {
    private val count = AtomicInteger(0)

    fun increment(): Int = count.incrementAndGet()

    fun decrement(): Int = count.decrementAndGet()

    fun get(): Int = count.get()
}
