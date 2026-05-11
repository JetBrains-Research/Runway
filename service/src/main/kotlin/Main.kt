package com.jetbrains.research

import com.jetbrains.research.config.ExecutionProperties
import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.context.properties.EnableConfigurationProperties
import org.springframework.boot.runApplication

@SpringBootApplication
@EnableConfigurationProperties(ExecutionProperties::class)
class PythonExecutorServiceApplication

fun main(args: Array<String>) {
    runApplication<PythonExecutorServiceApplication>(*args)
}
