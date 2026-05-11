package com.jetbrains.research.controller

import com.jetbrains.research.model.DlqEntry
import com.jetbrains.research.service.ExecutionQueueService
import org.springframework.http.ResponseEntity
import org.springframework.web.bind.annotation.DeleteMapping
import org.springframework.web.bind.annotation.PostMapping
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RequestParam
import org.springframework.web.bind.annotation.RestController

@RestController
@RequestMapping("/api/v1/dlq")
class DlqController(
    private val executionQueueService: ExecutionQueueService,
) {
    @PostMapping
    suspend fun fetchMessages(
        @RequestParam(defaultValue = "100") limit: Int,
    ): ResponseEntity<List<DlqEntry>> {
        val clampedLimit = limit.coerceIn(0, 1000)
        val messages = executionQueueService.fetchAndRemoveDlqMessages(clampedLimit)
        return ResponseEntity.ok(messages)
    }

    @DeleteMapping
    suspend fun purge(): ResponseEntity<Void> {
        executionQueueService.purgeDlq()
        return ResponseEntity.noContent().build()
    }
}
