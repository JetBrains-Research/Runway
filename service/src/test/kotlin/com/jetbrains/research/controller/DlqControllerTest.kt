package com.jetbrains.research.controller

import com.jetbrains.research.model.DlqEntry
import com.jetbrains.research.model.ExecutionRequest
import com.jetbrains.research.model.ExecutionType
import com.jetbrains.research.service.ExecutionQueueService
import kotlinx.coroutines.runBlocking
import org.junit.jupiter.api.Test
import org.mockito.kotlin.any
import org.mockito.kotlin.verify
import org.mockito.kotlin.whenever
import org.springframework.beans.factory.annotation.Autowired
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest
import org.springframework.test.context.bean.override.mockito.MockitoBean
import org.springframework.test.web.reactive.server.WebTestClient

@WebFluxTest(controllers = [DlqController::class])
class DlqControllerTest {
    @Autowired
    private lateinit var webTestClient: WebTestClient

    @MockitoBean
    private lateinit var executionQueueService: ExecutionQueueService

    @Test
    fun `POST dlq returns 200 with DLQ entries`() {
        val entries =
            listOf(
                DlqEntry("job1", "timeout", ExecutionRequest("print()", 5000, null, ExecutionType.SAFE)),
                DlqEntry("job2", "error", ExecutionRequest("x = 1/0", 5000, null, ExecutionType.SAFE)),
            )
        runBlocking {
            whenever(executionQueueService.fetchAndRemoveDlqMessages(any())).thenReturn(entries)
        }

        webTestClient
            .post()
            .uri("/api/v1/dlq")
            .exchange()
            .expectStatus()
            .isOk
            .expectBody()
            .jsonPath("$.length()")
            .isEqualTo(2)
            .jsonPath("$[0].jobId")
            .isEqualTo("job1")
            .jsonPath("$[1].jobId")
            .isEqualTo("job2")
    }

    @Test
    fun `POST dlq clamps limit to 1000`() {
        runBlocking {
            whenever(executionQueueService.fetchAndRemoveDlqMessages(any())).thenReturn(emptyList())
        }

        webTestClient
            .post()
            .uri("/api/v1/dlq?limit=2000")
            .exchange()
            .expectStatus()
            .isOk

        runBlocking {
            verify(executionQueueService).fetchAndRemoveDlqMessages(1000)
        }
    }

    @Test
    fun `DELETE dlq returns 204`() {
        runBlocking {
            whenever(executionQueueService.purgeDlq()).thenReturn(Unit)
        }

        webTestClient
            .delete()
            .uri("/api/v1/dlq")
            .exchange()
            .expectStatus()
            .isNoContent
    }
}
