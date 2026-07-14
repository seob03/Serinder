package com.serinder.common;

import com.serinder.auth.AuthService.EmailAlreadyExistsException;
import com.serinder.auth.AuthService.InvalidCredentialsException;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.bind.MethodArgumentNotValidException;
import java.util.LinkedHashMap;
import java.util.UUID;
import org.springframework.http.converter.HttpMessageNotReadableException;

@RestControllerAdvice
public class GlobalExceptionHandler {
    @ExceptionHandler(EmailAlreadyExistsException.class)
    ResponseEntity<ApiError> emailAlreadyExists(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(error(
                "EMAIL_ALREADY_EXISTS", "An account with this email already exists", Map.of(), request));
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    ResponseEntity<ApiError> validation(MethodArgumentNotValidException exception, HttpServletRequest request) {
        Map<String, String> fieldErrors = new LinkedHashMap<>();
        exception.getBindingResult().getFieldErrors().forEach(error ->
                fieldErrors.putIfAbsent(error.getField(), error.getDefaultMessage()));
        return ResponseEntity.badRequest().body(error(
                "VALIDATION_ERROR", "Request validation failed", fieldErrors, request));
    }

    @ExceptionHandler(InvalidCredentialsException.class)
    ResponseEntity<ApiError> invalidCredentials(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(error(
                "INVALID_CREDENTIALS", "Email or password is incorrect", Map.of(), request));
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<ApiError> malformedJson(HttpServletRequest request) {
        return ResponseEntity.badRequest().body(error(
                "MALFORMED_JSON", "Request body is not valid JSON", Map.of(), request));
    }

    private ApiError error(String code, String message, Map<String, String> fieldErrors, HttpServletRequest request) {
        String requestId = request.getRequestId();
        String traceId = requestId == null || requestId.isBlank() ? UUID.randomUUID().toString() : requestId;
        return new ApiError(code, message, fieldErrors, traceId);
    }
}
