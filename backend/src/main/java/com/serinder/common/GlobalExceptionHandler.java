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
import com.serinder.calendarimport.CalendarImportFailedException;
import com.serinder.calendarimport.ConcurrentImportException;
import com.serinder.calendarimport.ImportTooLargeException;
import com.serinder.calendarimport.InvalidCalendarException;
import com.serinder.calendarsubscription.CalendarSubscriptionRefreshException;
import com.serinder.ecampus.EcampusAuthenticationException;
import com.serinder.ecampus.EcampusCalendarExportException;
import com.serinder.todo.TodoColorAlreadyExistsException;
import org.springframework.web.multipart.MaxUploadSizeExceededException;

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

    @ExceptionHandler(InvalidCalendarException.class)
    ResponseEntity<ApiError> invalidCalendar(InvalidCalendarException exception, HttpServletRequest request) {
        return ResponseEntity.badRequest().body(error(
                exception.getCode(), "Calendar file is invalid", Map.of(), request));
    }

    @ExceptionHandler({ImportTooLargeException.class, MaxUploadSizeExceededException.class})
    ResponseEntity<ApiError> importTooLarge(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.PAYLOAD_TOO_LARGE).body(error(
                "IMPORT_TOO_LARGE", "Calendar file exceeds the 5 MB limit", Map.of(), request));
    }

    @ExceptionHandler(ConcurrentImportException.class)
    ResponseEntity<ApiError> concurrentImport(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(error(
                "IMPORT_IN_PROGRESS", "Another calendar import is in progress", Map.of(), request));
    }

    @ExceptionHandler(CalendarImportFailedException.class)
    ResponseEntity<ApiError> importFailed(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR).body(error(
                "IMPORT_FAILED", "Calendar import failed", Map.of(), request));
    }

    @ExceptionHandler(CalendarSubscriptionRefreshException.class)
    ResponseEntity<ApiError> subscriptionRefreshFailed(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.BAD_GATEWAY).body(error(
                "CALENDAR_REFRESH_FAILED", "Calendar subscription refresh failed", Map.of(), request));
    }

    @ExceptionHandler(EcampusAuthenticationException.class)
    ResponseEntity<ApiError> ecampusAuthentication(
            EcampusAuthenticationException exception, HttpServletRequest request) {
        HttpStatus status = exception.isInvalidCredentials()
                ? HttpStatus.UNAUTHORIZED
                : HttpStatus.BAD_GATEWAY;
        return ResponseEntity.status(status).body(error(
                exception.getCode(),
                "eCampus authentication failed",
                Map.of(),
                request));
    }

    @ExceptionHandler(EcampusCalendarExportException.class)
    ResponseEntity<ApiError> ecampusCalendarExport(
            EcampusCalendarExportException exception, HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.BAD_GATEWAY).body(error(
                exception.getCode(),
                "eCampus calendar export failed",
                Map.of(),
                request));
    }

    @ExceptionHandler(ResourceNotFoundException.class)
    ResponseEntity<ApiError> notFound(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND).body(error(
                "NOT_FOUND", "Resource not found", Map.of(), request));
    }

    @ExceptionHandler(RequestValidationException.class)
    ResponseEntity<ApiError> requestValidation(RequestValidationException exception, HttpServletRequest request) {
        return ResponseEntity.badRequest().body(error(
                exception.getCode(), exception.getMessage(), Map.of(), request));
    }

    @ExceptionHandler(TodoColorAlreadyExistsException.class)
    ResponseEntity<ApiError> duplicateTodoColor(HttpServletRequest request) {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(error(
                "TODO_COLOR_ALREADY_EXISTS", "This color is already in your palette", Map.of(), request));
    }

    private ApiError error(String code, String message, Map<String, String> fieldErrors, HttpServletRequest request) {
        String requestId = request.getRequestId();
        String traceId = requestId == null || requestId.isBlank() ? UUID.randomUUID().toString() : requestId;
        return new ApiError(code, message, fieldErrors, traceId);
    }
}
