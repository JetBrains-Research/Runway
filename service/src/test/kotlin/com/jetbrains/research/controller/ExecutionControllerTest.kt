package com.jetbrains.research.controller

import com.jetbrains.research.config.InFlightRequestsCounter
import com.jetbrains.research.model.BatchExecutionResponse
import com.jetbrains.research.model.ExecutionResponse
import com.jetbrains.research.service.ExecutionService
import kotlinx.coroutines.runBlocking
import org.junit.jupiter.api.Test
import org.mockito.kotlin.any
import org.mockito.kotlin.anyOrNull
import org.mockito.kotlin.whenever
import org.springframework.beans.factory.annotation.Autowired
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest
import org.springframework.http.MediaType
import org.springframework.test.context.bean.override.mockito.MockitoBean
import org.springframework.test.web.reactive.server.WebTestClient

@WebFluxTest(controllers = [ExecutionController::class])
class ExecutionControllerTest {
    @Autowired
    private lateinit var webTestClient: WebTestClient

    @MockitoBean
    private lateinit var executionService: ExecutionService

    @MockitoBean
    private lateinit var inFlightRequestsCounter: InFlightRequestsCounter

    @Test
    fun `POST execute returns 200 with response body`() {
        val response = ExecutionResponse(0, "hello", "", 100)
        runBlocking {
            whenever(executionService.executeSnippet(any(), any(), anyOrNull(), any())).thenReturn(response)
        }

        webTestClient
            .post()
            .uri("/api/v1/execute")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("""{"snippet": "print('hello')", "timeoutMs": 5000, "executionType": "safe"}""")
            .exchange()
            .expectStatus()
            .isOk
            .expectBody()
            .jsonPath("$.exitCode")
            .isEqualTo(0)
            .jsonPath("$.stdout")
            .isEqualTo("hello")
    }

    @Test
    fun `POST execute with malformed JSON returns 400`() {
        webTestClient
            .post()
            .uri("/api/v1/execute")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("""{ not valid json """)
            .exchange()
            .expectStatus()
            .isBadRequest
            .expectBody()
            .jsonPath("$.status")
            .isEqualTo(400)
    }

    @Test
    fun `POST execute with invalid executionType returns 400`() {
        webTestClient
            .post()
            .uri("/api/v1/execute")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("""{"snippet": "print()", "executionType": "invalid_type"}""")
            .exchange()
            .expectStatus()
            .isBadRequest
    }

    @Test
    fun `POST execute batch returns 200 with batch response`() {
        val batchResponse =
            BatchExecutionResponse(
                listOf(ExecutionResponse(0, "1", "", 50), ExecutionResponse(0, "2", "", 60)),
            )
        runBlocking {
            whenever(executionService.executeBatch(any(), any())).thenReturn(batchResponse)
        }

        webTestClient
            .post()
            .uri("/api/v1/execute/batch")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(
                """{"requests": [{"snippet": "print(1)"}, {"snippet": "print(2)"}], "batchTimeoutMs": 30000}""",
            ).exchange()
            .expectStatus()
            .isOk
            .expectBody()
            .jsonPath("$.responses.length()")
            .isEqualTo(2)
    }

    @Test
    fun `POST execute batch returns 400 when service throws IllegalArgumentException`() {
        runBlocking {
            whenever(executionService.executeBatch(any(), any()))
                .thenThrow(IllegalArgumentException("Batch requests list cannot be empty"))
        }

        webTestClient
            .post()
            .uri("/api/v1/execute/batch")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("""{"requests": [], "batchTimeoutMs": 30000}""")
            .exchange()
            .expectStatus()
            .isBadRequest
            .expectBody()
            .jsonPath("$.error")
            .isEqualTo("Bad Request")
            .jsonPath("$.message")
            .isEqualTo("Batch requests list cannot be empty")
    }

    @Test
    fun `unknown endpoint returns 404`() {
        webTestClient
            .get()
            .uri("/api/v1/nonexistent")
            .exchange()
            .expectStatus()
            .isNotFound
            .expectBody()
            .jsonPath("$.error")
            .isEqualTo("Not Found")
            .jsonPath("$.status")
            .isEqualTo(404)
    }
}
