package com.jetbrains.research.controller

import org.slf4j.LoggerFactory
import org.springframework.core.codec.DecodingException
import org.springframework.http.HttpStatus
import org.springframework.http.ResponseEntity
import org.springframework.web.bind.annotation.ExceptionHandler
import org.springframework.web.bind.annotation.RestControllerAdvice
import org.springframework.web.bind.support.WebExchangeBindException
import org.springframework.web.reactive.resource.NoResourceFoundException
import org.springframework.web.server.ResponseStatusException
import org.springframework.web.server.ServerWebInputException

data class ErrorResponse(
    val error: String,
    val message: String,
    val status: Int,
    val exceptionType: String? = null,
)

@RestControllerAdvice
class GlobalExceptionHandler {
    private val logger = LoggerFactory.getLogger(GlobalExceptionHandler::class.java)

    @ExceptionHandler(NoResourceFoundException::class)
    fun handleNoResourceFoundException(ex: NoResourceFoundException): ResponseEntity<ErrorResponse> {
        logger.error("Resource not found: ${ex.message}")
        return ResponseEntity
            .status(HttpStatus.NOT_FOUND)
            .body(
                ErrorResponse(
                    error = "Not Found",
                    message = ex.message ?: "The requested resource was not found",
                    status = HttpStatus.NOT_FOUND.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }

    @ExceptionHandler(ResponseStatusException::class)
    fun handleResponseStatusException(ex: ResponseStatusException): ResponseEntity<ErrorResponse> {
        logger.error("Response status exception: ${ex.message}")
        return ResponseEntity
            .status(ex.statusCode)
            .body(
                ErrorResponse(
                    error = ex.statusCode.toString(),
                    message = ex.reason ?: ex.message ?: "Request failed",
                    status = ex.statusCode.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }

    @ExceptionHandler(ServerWebInputException::class)
    fun handleServerWebInputException(ex: ServerWebInputException): ResponseEntity<ErrorResponse> {
        logger.error("Invalid input: ${ex.message}")
        val detailedMessage =
            if (ex.cause is DecodingException) {
                val cause = ex.cause as DecodingException
                "Invalid request body: ${cause.message}"
            } else {
                ex.reason ?: "Invalid request body format"
            }
        return ResponseEntity
            .status(HttpStatus.BAD_REQUEST)
            .body(
                ErrorResponse(
                    error = "Bad Request",
                    message = detailedMessage,
                    status = HttpStatus.BAD_REQUEST.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }

    @ExceptionHandler(WebExchangeBindException::class)
    fun handleWebExchangeBindException(ex: WebExchangeBindException): ResponseEntity<ErrorResponse> {
        logger.error("Validation error: ${ex.message}")
        val errors = ex.bindingResult.fieldErrors.joinToString(", ") { "${it.field}: ${it.defaultMessage}" }
        return ResponseEntity
            .status(HttpStatus.BAD_REQUEST)
            .body(
                ErrorResponse(
                    error = "Bad Request",
                    message = "Validation failed: $errors",
                    status = HttpStatus.BAD_REQUEST.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }

    @ExceptionHandler(DecodingException::class)
    fun handleDecodingException(ex: DecodingException): ResponseEntity<ErrorResponse> {
        logger.error("Decoding error: ${ex.message}")
        return ResponseEntity
            .status(HttpStatus.BAD_REQUEST)
            .body(
                ErrorResponse(
                    error = "Bad Request",
                    message = "Invalid request body: ${ex.message}",
                    status = HttpStatus.BAD_REQUEST.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }

    @ExceptionHandler(IllegalArgumentException::class)
    fun handleIllegalArgumentException(ex: IllegalArgumentException): ResponseEntity<ErrorResponse> {
        logger.error("Invalid request: ${ex.message}", ex)
        return ResponseEntity
            .status(HttpStatus.BAD_REQUEST)
            .body(
                ErrorResponse(
                    error = "Bad Request",
                    message = ex.message ?: "Invalid request parameters",
                    status = HttpStatus.BAD_REQUEST.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }

    @ExceptionHandler(Exception::class)
    fun handleGenericException(ex: Exception): ResponseEntity<ErrorResponse> {
        logger.error("Internal error: ${ex.message}", ex)
        return ResponseEntity
            .status(HttpStatus.INTERNAL_SERVER_ERROR)
            .body(
                ErrorResponse(
                    error = "Internal Server Error",
                    message = "An unexpected error occurred",
                    status = HttpStatus.INTERNAL_SERVER_ERROR.value(),
                    exceptionType = ex::class.simpleName,
                ),
            )
    }
}
