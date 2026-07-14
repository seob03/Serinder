package com.serinder.auth;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.Cookie;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import jakarta.validation.constraints.Email;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.security.web.csrf.CookieCsrfTokenRepository;
import org.springframework.security.web.authentication.session.SessionAuthenticationStrategy;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
class AuthController {
    private final AuthService authService;
    private final SecurityContextRepository securityContextRepository;
    private final AuthenticationManager authenticationManager;
    private final CookieCsrfTokenRepository csrfTokenRepository;
    private final SessionAuthenticationStrategy sessionAuthenticationStrategy;

    AuthController(
            AuthService authService,
            SecurityContextRepository securityContextRepository,
            AuthenticationManager authenticationManager,
            CookieCsrfTokenRepository csrfTokenRepository,
            SessionAuthenticationStrategy sessionAuthenticationStrategy) {
        this.authService = authService;
        this.securityContextRepository = securityContextRepository;
        this.authenticationManager = authenticationManager;
        this.csrfTokenRepository = csrfTokenRepository;
        this.sessionAuthenticationStrategy = sessionAuthenticationStrategy;
    }

    @PostMapping("/signup")
    @ResponseStatus(HttpStatus.CREATED)
    CurrentUserResponse signup(
            @Valid @RequestBody SignupRequest body,
            HttpServletRequest request,
            HttpServletResponse response) {
        User user = authService.signup(body.email(), body.password());
        SecurityContext context = SecurityContextHolder.createEmptyContext();
        Authentication authentication = UsernamePasswordAuthenticationToken.authenticated(
                user.getEmail(), null, java.util.List.of());
        context.setAuthentication(authentication);
        sessionAuthenticationStrategy.onAuthentication(authentication, request, response);
        securityContextRepository.saveContext(context, request, response);
        addSessionCookie(request, response);
        return new CurrentUserResponse(user.getId(), user.getEmail());
    }

    @PostMapping("/login")
    CurrentUserResponse login(
            @Valid @RequestBody LoginRequest body,
            HttpServletRequest request,
            HttpServletResponse response) {
        Authentication result;
        try {
            result = authenticationManager.authenticate(
                    UsernamePasswordAuthenticationToken.unauthenticated(
                            AuthService.normalizeEmail(body.email()), body.password()));
        } catch (AuthenticationException exception) {
            throw new AuthService.InvalidCredentialsException();
        }
        SecurityContext context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(result);
        sessionAuthenticationStrategy.onAuthentication(result, request, response);
        securityContextRepository.saveContext(context, request, response);
        addSessionCookie(request, response);
        User user = authService.requireByEmail(result.getName());
        return new CurrentUserResponse(user.getId(), user.getEmail());
    }

    @GetMapping("/me")
    CurrentUserResponse me(Authentication authentication) {
        User user = authService.requireByEmail(authentication.getName());
        return new CurrentUserResponse(user.getId(), user.getEmail());
    }

    @PostMapping("/logout")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void logout(HttpServletRequest request, HttpServletResponse response) {
        SecurityContext emptyContext = SecurityContextHolder.createEmptyContext();
        securityContextRepository.saveContext(emptyContext, request, response);
        SecurityContextHolder.clearContext();
        if (request.getSession(false) != null) {
            request.getSession(false).invalidate();
        }
        Cookie sessionCookie = new Cookie("JSESSIONID", "");
        sessionCookie.setHttpOnly(true);
        sessionCookie.setSecure(request.isSecure());
        sessionCookie.setPath("/");
        sessionCookie.setMaxAge(0);
        sessionCookie.setAttribute("SameSite", "Lax");
        response.addCookie(sessionCookie);
    }

    @GetMapping("/csrf")
    CsrfResponse csrf(HttpServletRequest request, HttpServletResponse response) {
        CsrfToken csrfToken = csrfTokenRepository.loadToken(request);
        if (csrfToken == null) {
            csrfToken = csrfTokenRepository.generateToken(request);
            csrfTokenRepository.saveToken(csrfToken, request, response);
        }
        return new CsrfResponse(csrfToken.getToken());
    }

    private void addSessionCookie(HttpServletRequest request, HttpServletResponse response) {
        Cookie sessionCookie = new Cookie("JSESSIONID", request.getSession().getId());
        sessionCookie.setHttpOnly(true);
        sessionCookie.setSecure(request.isSecure());
        sessionCookie.setPath("/");
        sessionCookie.setAttribute("SameSite", "Lax");
        response.addCookie(sessionCookie);
    }

    record SignupRequest(
            @NotBlank @Email String email,
            @NotBlank @Size(min = 12) String password) {
        SignupRequest {
            email = email == null ? null : AuthService.normalizeEmail(email);
        }
    }
    record LoginRequest(@NotBlank @Email String email, @NotBlank String password) {
        LoginRequest {
            email = email == null ? null : AuthService.normalizeEmail(email);
        }
    }
    record CsrfResponse(String token) {}
}
