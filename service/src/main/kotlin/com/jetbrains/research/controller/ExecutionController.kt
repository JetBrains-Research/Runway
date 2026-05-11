package com.jetbrains.research.controller

import com.jetbrains.research.config.InFlightRequestsCounter
import com.jetbrains.research.model.BatchExecutionRequest
import com.jetbrains.research.model.BatchExecutionResponse
import com.jetbrains.research.model.ExecutionRequest
import com.jetbrains.research.model.ExecutionResponse
import com.jetbrains.research.service.ExecutionService
import org.springframework.http.ResponseEntity
import org.springframework.web.bind.annotation.PostMapping
import org.springframework.web.bind.annotation.RequestBody
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RestController

@RestController
@RequestMapping("/api/v1")
class ExecutionController(
    private val executionService: ExecutionService,
    private val counter: InFlightRequestsCounter,
) {
    @PostMapping("/execute")
    suspend fun execute(
        @RequestBody request: ExecutionRequest,
    ): ResponseEntity<ExecutionResponse> {
        try {
            counter.increment()
            val response =
                executionService.executeSnippet(
                    snippet = request.snippet,
                    timeoutMs = request.timeoutMs,
                    stdin = request.stdin,
                    executionType = request.executionType,
                )
            return ResponseEntity.ok(response)
        } finally {
            counter.decrement()
        }
    }

    @PostMapping("/execute/batch")
    suspend fun executeBatch(
        @RequestBody request: BatchExecutionRequest,
    ): ResponseEntity<BatchExecutionResponse> {
        try {
            counter.increment()
            val response = executionService.executeBatch(request.requests, request.batchTimeoutMs)
            return ResponseEntity.ok(response)
        } finally {
            counter.decrement()
        }
    }
}
