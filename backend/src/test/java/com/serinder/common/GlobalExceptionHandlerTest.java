package com.serinder.common;

import static org.assertj.core.api.Assertions.assertThat;

import com.serinder.ecampus.EcampusAuthenticationException;
import com.serinder.ecampus.EcampusCalendarExportException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.mock.web.MockHttpServletRequest;

class GlobalExceptionHandlerTest {
    private final GlobalExceptionHandler handler = new GlobalExceptionHandler();

    @Test
    void mapsInvalidEcampusCredentialsToUnauthorized() {
        ResponseEntity<ApiError> response = handler.ecampusAuthentication(
                new EcampusAuthenticationException("ECAMPUS_INVALID_CREDENTIALS"),
                new MockHttpServletRequest());

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().code()).isEqualTo("ECAMPUS_INVALID_CREDENTIALS");
        assertThat(response.getBody().message()).isEqualTo("eCampus authentication failed");
    }

    @Test
    void mapsUpstreamEcampusFailuresToBadGateway() {
        ResponseEntity<ApiError> response = handler.ecampusAuthentication(
                new EcampusAuthenticationException("ECAMPUS_SSO_FAILED"),
                new MockHttpServletRequest());

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.BAD_GATEWAY);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().code()).isEqualTo("ECAMPUS_SSO_FAILED");
    }

    @Test
    void mapsEcampusCalendarExportFailuresToBadGateway() {
        ResponseEntity<ApiError> response = handler.ecampusCalendarExport(
                new EcampusCalendarExportException("ECAMPUS_EXPORT_RESPONSE_INVALID"),
                new MockHttpServletRequest());

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.BAD_GATEWAY);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().code())
                .isEqualTo("ECAMPUS_EXPORT_RESPONSE_INVALID");
        assertThat(response.getBody().message())
                .isEqualTo("eCampus calendar export failed");
    }
}
