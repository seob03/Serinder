package com.serinder.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Instant;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;

class DevAutoLoginFilterTest {
    private final UserRepository users = mock(UserRepository.class);

    @AfterEach
    void clearSecurityContext() {
        SecurityContextHolder.clearContext();
    }

    @Test
    void authenticatesConfiguredUserForLoopbackRequest() throws Exception {
        User user = user("student@example.com");
        when(users.findByEmail("student@example.com")).thenReturn(Optional.of(user));
        DevAutoLoginFilter filter = new DevAutoLoginFilter(users, " STUDENT@example.com ");
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/auth/me");
        request.setRemoteAddr("127.0.0.1");
        AtomicReference<Authentication> authentication = new AtomicReference<>();

        filter.doFilter(request, new MockHttpServletResponse(),
                (ignoredRequest, ignoredResponse) -> authentication.set(
                        SecurityContextHolder.getContext().getAuthentication()));

        assertThat(authentication.get()).isNotNull();
        assertThat(authentication.get().getName()).isEqualTo("student@example.com");
        assertThat(authentication.get().getAuthorities())
                .extracting("authority")
                .containsExactly("USER");
    }

    @Test
    void ignoresRequestsThatDoNotComeFromLoopback() throws Exception {
        DevAutoLoginFilter filter = new DevAutoLoginFilter(users, "student@example.com");
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/auth/me");
        request.setRemoteAddr("192.168.0.12");
        AtomicReference<Authentication> authentication = new AtomicReference<>();

        filter.doFilter(request, new MockHttpServletResponse(),
                (ignoredRequest, ignoredResponse) -> authentication.set(
                        SecurityContextHolder.getContext().getAuthentication()));

        assertThat(authentication.get()).isNull();
        verify(users, never()).findByEmail("student@example.com");
    }

    @Test
    void leavesRequestUnauthenticatedWhenConfiguredUserDoesNotExist() throws Exception {
        when(users.findByEmail("missing@example.com")).thenReturn(Optional.empty());
        DevAutoLoginFilter filter = new DevAutoLoginFilter(users, "missing@example.com");
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/auth/me");
        request.setRemoteAddr("::1");
        AtomicReference<Authentication> authentication = new AtomicReference<>();

        filter.doFilter(request, new MockHttpServletResponse(),
                (ignoredRequest, ignoredResponse) -> authentication.set(
                        SecurityContextHolder.getContext().getAuthentication()));

        assertThat(authentication.get()).isNull();
    }

    private User user(String email) {
        return new User(UUID.randomUUID(), email, "unused-password-hash", Instant.now());
    }
}
