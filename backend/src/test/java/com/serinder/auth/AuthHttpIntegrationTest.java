package com.serinder.auth;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.test.annotation.DirtiesContext;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
class AuthHttpIntegrationTest {
    @Autowired
    TestRestTemplate rest;

    @Autowired
    UserRepository users;

    @BeforeEach
    void cleanDatabase() {
        users.deleteAll();
    }

    @Test
    void signupAcceptsRealCsrfCookieAndHeaderOverHttp() {
        ResponseEntity<Map> csrf = rest.getForEntity("/api/auth/csrf", Map.class);
        String xsrfCookie = firstCookie(csrf, "XSRF-TOKEN");
        assertThat(xsrfCookie).isNotBlank();

        HttpHeaders headers = new HttpHeaders();
        headers.add(HttpHeaders.CONTENT_TYPE, "application/json");
        headers.add(HttpHeaders.COOKIE, "XSRF-TOKEN=" + xsrfCookie);
        headers.add("X-XSRF-TOKEN", xsrfCookie);

        ResponseEntity<CurrentUserResponse> signup = rest.exchange(
                "/api/auth/signup",
                HttpMethod.POST,
                new HttpEntity<>("""
                        {"email":"student@example.com","password":"strong-pass-123"}
                        """, headers),
                CurrentUserResponse.class);

        assertThat(signup.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        assertThat(signup.getBody().email()).isEqualTo("student@example.com");
    }

    private String firstCookie(ResponseEntity<?> response, String name) {
        List<String> cookies = response.getHeaders().get(HttpHeaders.SET_COOKIE);
        assertThat(cookies).isNotNull();
        return cookies.stream()
                .filter(cookie -> cookie.startsWith(name + "="))
                .map(cookie -> cookie.substring((name + "=").length()).split(";", 2)[0])
                .findFirst()
                .orElseThrow();
    }
}
