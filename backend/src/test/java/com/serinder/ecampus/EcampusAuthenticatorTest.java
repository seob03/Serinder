package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class EcampusAuthenticatorTest {
    private enum Mode {
        SUCCESS,
        INVALID_CREDENTIALS,
        MISSING_PORTAL_COOKIE,
        MISSING_MOODLE_SESSION
    }

    private HttpServer server;
    private URI baseUri;
    private EcampusProperties properties;
    private final AtomicReference<Mode> mode = new AtomicReference<>(Mode.SUCCESS);
    private final AtomicReference<Map<String, String>> portalForm =
            new AtomicReference<>(Map.of());
    private final AtomicReference<String> portalReferer = new AtomicReference<>();
    private final AtomicReference<String> ssoCookie = new AtomicReference<>();
    private final AtomicReference<EcampusHttpSession> createdSession =
            new AtomicReference<>();
    private final AtomicInteger ssoRequests = new AtomicInteger();

    @BeforeEach
    void startServer() throws IOException {
        server = HttpServer.create(new InetSocketAddress(0), 0);
        server.createContext("/portal-login", this::handlePortalLogin);
        server.createContext("/portal-home", exchange -> respond(exchange, 200, "portal"));
        server.createContext("/sso", this::handleSso);
        server.createContext("/ecampus", exchange -> respond(exchange, 200, "ecampus"));
        server.start();

        baseUri = URI.create("http://localhost:" + server.getAddress().getPort());
        properties = new EcampusProperties(
                baseUri.resolve("/login-page"),
                baseUri.resolve("/portal-login"),
                baseUri.resolve("/portal-home").toString(),
                baseUri.resolve("/login-page"),
                baseUri.resolve("/sso"),
                baseUri.resolve("/export"),
                baseUri.resolve("/dashboard"),
                Duration.ofSeconds(2),
                Duration.ofSeconds(2),
                64 * 1024);
    }

    @AfterEach
    void stopServer() {
        server.stop(0);
    }

    @Test
    void authenticatesPortalThenCreatesMoodleSession() {
        EcampusAuthenticator authenticator = authenticator();

        try (EcampusHttpSession session =
                authenticator.authenticate("22010000", "p&ss=word")) {
            assertThat(session.hasCookie("PO1_JSESSIONID")).isTrue();
            assertThat(session.hasCookie("ssotoken")).isTrue();
            assertThat(session.hasCookie("MoodleSession")).isTrue();
        }

        assertThat(portalForm.get())
                .containsEntry("id", "22010000")
                .containsEntry("password", "p&ss=word")
                .containsEntry("rtUrl", properties.portalRedirectUrl());
        assertThat(portalReferer.get()).isEqualTo(properties.portalReferer().toString());
        assertThat(ssoCookie.get())
                .contains("PO1_JSESSIONID=portal-session")
                .contains("ssotoken=sso-token");
        assertThat(ssoRequests.get()).isEqualTo(1);
    }

    @Test
    void rejectsInvalidCredentialsWithoutCallingSso() {
        mode.set(Mode.INVALID_CREDENTIALS);
        EcampusAuthenticator authenticator = authenticator();

        assertThatThrownBy(() -> authenticator.authenticate("22010000", "wrong-password"))
                .isInstanceOf(EcampusAuthenticationException.class)
                .hasMessage("ECAMPUS_INVALID_CREDENTIALS")
                .hasMessageNotContaining("22010000")
                .hasMessageNotContaining("wrong-password");

        assertThat(ssoRequests.get()).isZero();
        assertThat(createdSession.get().hasCookie("PO1_JSESSIONID")).isFalse();
    }

    @Test
    void rejectsPortalLoginWhenRequiredCookiesAreMissing() {
        mode.set(Mode.MISSING_PORTAL_COOKIE);
        EcampusAuthenticator authenticator = authenticator();

        assertThatThrownBy(() -> authenticator.authenticate("22010000", "secret"))
                .isInstanceOf(EcampusAuthenticationException.class)
                .hasMessage("ECAMPUS_PORTAL_LOGIN_FAILED");

        assertThat(ssoRequests.get()).isZero();
        assertThat(createdSession.get().hasCookie("ssotoken")).isFalse();
    }

    @Test
    void rejectsSsoWhenMoodleSessionIsMissing() {
        mode.set(Mode.MISSING_MOODLE_SESSION);
        EcampusAuthenticator authenticator = authenticator();

        assertThatThrownBy(() -> authenticator.authenticate("22010000", "secret"))
                .isInstanceOf(EcampusAuthenticationException.class)
                .hasMessage("ECAMPUS_SSO_FAILED");

        assertThat(ssoRequests.get()).isEqualTo(1);
        assertThat(createdSession.get().hasCookie("PO1_JSESSIONID")).isFalse();
        assertThat(createdSession.get().hasCookie("ssotoken")).isFalse();
    }

    private EcampusAuthenticator authenticator() {
        return new EcampusAuthenticator(properties, () -> {
            EcampusHttpSession session =
                    EcampusHttpSession.create(properties.connectTimeout());
            createdSession.set(session);
            return session;
        });
    }

    private void handlePortalLogin(HttpExchange exchange) throws IOException {
        portalReferer.set(exchange.getRequestHeaders().getFirst("Referer"));
        portalForm.set(parseForm(new String(
                exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8)));

        if (mode.get() == Mode.INVALID_CREDENTIALS) {
            respond(exchange, 401, "invalid login");
            return;
        }

        exchange.getResponseHeaders().add(
                "Set-Cookie", "PO1_JSESSIONID=portal-session; Path=/; HttpOnly");
        if (mode.get() != Mode.MISSING_PORTAL_COOKIE) {
            exchange.getResponseHeaders()
                    .add("Set-Cookie", "ssotoken=sso-token; Path=/; HttpOnly");
        }
        exchange.getResponseHeaders().add("Location", "/portal-home");
        respond(exchange, 302, "");
    }

    private void handleSso(HttpExchange exchange) throws IOException {
        ssoRequests.incrementAndGet();
        ssoCookie.set(exchange.getRequestHeaders().getFirst("Cookie"));
        if (mode.get() != Mode.MISSING_MOODLE_SESSION) {
            exchange.getResponseHeaders().add(
                    "Set-Cookie", "MoodleSession=moodle-session; Path=/; HttpOnly");
        }
        exchange.getResponseHeaders().add("Location", "/ecampus");
        respond(exchange, 303, "");
    }

    private static Map<String, String> parseForm(String body) {
        Map<String, String> values = new LinkedHashMap<>();
        Arrays.stream(body.split("&"))
                .map(pair -> pair.split("=", 2))
                .forEach(pair -> values.put(
                        decode(pair[0]), pair.length == 2 ? decode(pair[1]) : ""));
        return values;
    }

    private static String decode(String value) {
        return URLDecoder.decode(value, StandardCharsets.UTF_8);
    }

    private static void respond(
            HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }
}
