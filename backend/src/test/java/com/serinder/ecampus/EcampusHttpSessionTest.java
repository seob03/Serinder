package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class EcampusHttpSessionTest {
    private HttpServer server;
    private URI baseUri;
    private final AtomicReference<String> receivedCookie = new AtomicReference<>();

    @BeforeEach
    void startServer() throws IOException {
        server = HttpServer.create(new InetSocketAddress(0), 0);
        server.createContext("/login", exchange -> {
            exchange.getResponseHeaders().add(
                    "Set-Cookie",
                    "MoodleSession=fake-session; Path=/; HttpOnly");
            exchange.getResponseHeaders().add("Location", "/calendar");
            respond(exchange, 302, "");
        });
        server.createContext("/calendar", exchange -> {
            receivedCookie.set(exchange.getRequestHeaders().getFirst("Cookie"));
            respond(exchange, 200, "calendar");
        });
        server.createContext("/broken", exchange -> respond(
                exchange,
                500,
                "secret-response-that-must-not-leak"));
        server.start();
        baseUri = URI.create("http://localhost:" + server.getAddress().getPort());
    }

    @AfterEach
    void stopServer() {
        server.stop(0);
    }

    @Test
    void followsRedirectsAndKeepsCookiesOnlyUntilClosed() {
        EcampusHttpSession session = EcampusHttpSession.create(Duration.ofSeconds(2));

        HttpResponse<String> response = session.send(
                HttpRequest.newBuilder(baseUri.resolve("/login")).GET().build(),
                HttpResponse.BodyHandlers.ofString());

        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(response.body()).isEqualTo("calendar");
        assertThat(receivedCookie.get()).contains("MoodleSession=fake-session");
        assertThat(session.hasCookie("MoodleSession")).isTrue();

        session.close();

        assertThat(session.hasCookie("MoodleSession")).isFalse();
    }

    @Test
    void wrapsHttpFailuresWithoutLeakingResponseContent() {
        try (EcampusHttpSession session =
                EcampusHttpSession.create(Duration.ofSeconds(2))) {
            assertThatThrownBy(() -> session.requireSuccess(
                    HttpRequest.newBuilder(baseUri.resolve("/broken")).GET().build(),
                    HttpResponse.BodyHandlers.ofString(),
                    "TEST_FAILED"))
                    .isInstanceOf(EcampusHttpException.class)
                    .hasMessage("TEST_FAILED")
                    .hasMessageNotContaining("secret-response-that-must-not-leak");
        }
    }

    private static void respond(
            HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }
}
