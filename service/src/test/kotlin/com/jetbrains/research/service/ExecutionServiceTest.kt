package com.jetbrains.research.service

import com.jetbrains.research.model.ExecutionRequest
import com.jetbrains.research.model.ExecutionResponse
import com.jetbrains.research.model.ExecutionType
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test
import org.mockito.Mock
import org.mockito.MockitoAnnotations
import org.mockito.kotlin.any
import org.mockito.kotlin.anyOrNull
import org.mockito.kotlin.whenever
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class ExecutionServiceTest {
    @Mock
    private lateinit var queueService: ExecutionQueueService

    private lateinit var service: ExecutionService

    @BeforeEach
    fun setUp() {
        MockitoAnnotations.openMocks(this)
        service = ExecutionService(queueService)
    }

    @Test
    fun `executeSnippet delegates to queue service and returns response`() =
        runBlocking {
            val expected = ExecutionResponse(0, "hello", "", 100)
            whenever(queueService.request(any(), any(), any(), anyOrNull(), any())).thenReturn(expected)

            val result = service.executeSnippet("print('hello')", 5000, null, ExecutionType.SAFE)

            assertEquals(expected, result)
        }

    @Test
    fun `executeSnippet wraps exceptions into error response`() =
        runBlocking {
            whenever(queueService.request(any(), any(), any(), anyOrNull(), any()))
                .thenThrow(RuntimeException("queue failure"))

            val result = service.executeSnippet("print()", 5000, null, ExecutionType.SAFE)

            assertEquals(1, result.exitCode)
            assertEquals("", result.stdout)
            assertTrue(result.stderr.contains("Service error:"))
            assertTrue(result.stderr.contains("queue failure"))
        }

    @Test
    fun `executeSnippet rethrows CancellationException`(): Unit =
        runBlocking {
            whenever(queueService.request(any(), any(), any(), anyOrNull(), any()))
                .thenThrow(CancellationException("cancelled"))

            assertFailsWith<CancellationException> {
                service.executeSnippet("print()", 5000, null, ExecutionType.SAFE)
            }
        }

    @Test
    fun `executeBatch returns response for each request`() =
        runBlocking {
            val response = ExecutionResponse(0, "ok", "", 50)
            whenever(queueService.request(any(), any(), any(), anyOrNull(), any())).thenReturn(response)

            val result =
                service.executeBatch(
                    listOf(ExecutionRequest("print(1)"), ExecutionRequest("print(2)")),
                    30000,
                )

            assertEquals(2, result.responses.size)
            result.responses.forEach { assertEquals(0, it.exitCode) }
        }

    @Test
    fun `executeBatch throws for empty requests list`(): Unit =
        runBlocking {
            assertFailsWith<IllegalArgumentException> {
                service.executeBatch(emptyList(), 30000)
            }
        }

    @Test
    fun `executeBatch throws for zero timeout`(): Unit =
        runBlocking {
            assertFailsWith<IllegalArgumentException> {
                service.executeBatch(listOf(ExecutionRequest("print()")), 0)
            }
        }

    @Test
    fun `executeBatch throws for negative timeout`(): Unit =
        runBlocking {
            assertFailsWith<IllegalArgumentException> {
                service.executeBatch(listOf(ExecutionRequest("print()")), -500)
            }
        }
}
