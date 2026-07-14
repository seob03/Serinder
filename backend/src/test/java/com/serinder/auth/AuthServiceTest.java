package com.serinder.auth;

import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

@SpringBootTest
class AuthServiceTest {
    @Autowired
    AuthService authService;

    @Autowired
    UserRepository users;

    @BeforeEach
    void cleanDatabase() {
        users.deleteAll();
    }

    @Test
    void signupRejectsShortPasswordAtServiceBoundary() {
        assertThatThrownBy(() -> authService.signup("student@example.com", "eleven-char"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("12");
    }
}
