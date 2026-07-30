package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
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

class EcampusCalendarExportClientTest {
    private enum Mode {
        SUCCESS,
        LOGIN_REDIRECT,
        MISSING_FORM,
        CROSS_ORIGIN_ACTION,
        NON_CALENDAR,
        TOO_LARGE
    }

    private static final int MAX_BYTES = 5 * 1024 * 1024;

    private HttpServer server;
    private URI baseUri;
    private EcampusProperties properties;
    private byte[] exportPage;
    private byte[] calendar;
    private final AtomicReference<Mode> mode = new AtomicReference<>(Mode.SUCCESS);
    private final AtomicReference<Map<String, String>> submittedForm =
            new AtomicReference<>(Map.of());
    private final AtomicInteger exportPageGets = new AtomicInteger();
    private final AtomicInteger exportPosts = new AtomicInteger();

    @BeforeEach
    void startServer() throws IOException {
        exportPage = resource("/ecampus/calendar-export.html");
        calendar = resource("/ecampus/calendar-export.ics");

        server = HttpServer.create(new InetSocketAddress(0), 0);
        server.createContext("/calendar/export.php", this::handleExport);
        server.createContext("/login", exchange ->
                respond(exchange, 200, "text/html", "<form id=\"login\"></form>".getBytes()));
        server.start();

        baseUri = URI.create("http://localhost:" + server.getAddress().getPort());
        properties = new EcampusProperties(
                baseUri.resolve("/portal-login-page"),
                baseUri.resolve("/portal-login"),
                "",
                baseUri.resolve("/portal-login-page"),
                baseUri.resolve("/sso"),
                baseUri.resolve("/calendar/export.php"),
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
    void submitsMoodleExportFormAndReturnsIcsBytes() {
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        try (EcampusHttpSession session =
                EcampusHttpSession.create(properties.connectTimeout())) {
            byte[] result = client.download(session);

            assertThat(new String(result, StandardCharsets.UTF_8))
                    .startsWith("BEGIN:VCALENDAR")
                    .contains("UID:fake-event-1@ecampus.example");
        }

        assertThat(exportPageGets.get()).isEqualTo(1);
        assertThat(exportPosts.get()).isEqualTo(1);
        assertThat(submittedForm.get())
                .containsEntry("sesskey", "fake-sesskey")
                .containsEntry("_qf__core_calendar_export_form", "1")
                .containsEntry("events[exportevents]", "all")
                .containsEntry("period[timeperiod]", "custom")
                .containsEntry("export", "내보내기");
    }

    @Test
    void rejectsLoginRedirectOrMissingExportForm() {
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        mode.set(Mode.LOGIN_REDIRECT);
        assertDownloadFails(client, "ECAMPUS_EXPORT_PAGE_INVALID");

        mode.set(Mode.MISSING_FORM);
        assertDownloadFails(client, "ECAMPUS_EXPORT_PAGE_INVALID");
        assertThat(exportPosts.get()).isZero();
    }

    @Test
    void rejectsCrossOriginFormAction() {
        mode.set(Mode.CROSS_ORIGIN_ACTION);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_PAGE_INVALID");

        assertThat(exportPosts.get()).isZero();
    }

    @Test
    void rejectsNonCalendarResponse() {
        mode.set(Mode.NON_CALENDAR);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_RESPONSE_INVALID");
    }

    @Test
    void rejectsResponseOverFiveMegabytes() {
        mode.set(Mode.TOO_LARGE);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_TOO_LARGE");
    }

    private void assertDownloadFails(
            EcampusCalendarExportClient client, String expectedCode) {
        try (EcampusHttpSession session =
                EcampusHttpSession.create(properties.connectTimeout())) {
            assertThatThrownBy(() -> client.download(session))
                    .isInstanceOf(EcampusCalendarExportException.class)
                    .hasMessage(expectedCode);
        }
    }

    private void handleExport(HttpExchange exchange) throws IOException {
        if ("GET".equals(exchange.getRequestMethod())) {
            exportPageGets.incrementAndGet();
            switch (mode.get()) {
                case LOGIN_REDIRECT -> {
                    exchange.getResponseHeaders().add("Location", "/login");
                    respond(exchange, 302, "text/html", new byte[0]);
                }
                case MISSING_FORM -> respond(
                        exchange, 200, "text/html", "<html>no export form</html>".getBytes());
                case CROSS_ORIGIN_ACTION -> respond(
                        exchange,
                        200,
                        "text/html",
                        "<form action=\"https://evil.example/steal\">"
                                .concat("<input name=\"sesskey\" value=\"fake\"></form>")
                                .getBytes(StandardCharsets.UTF_8));
                default -> respond(exchange, 200, "text/html", exportPage);
            }
            return;
        }

        exportPosts.incrementAndGet();
        submittedForm.set(parseForm(new String(
                exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8)));
        switch (mode.get()) {
            case NON_CALENDAR -> respond(
                    exchange,
                    200,
                    "text/html",
                    "<html>unexpected page</html>".getBytes(StandardCharsets.UTF_8));
            case TOO_LARGE -> respond(
                    exchange,
                    200,
                    "text/calendar",
                    new byte[MAX_BYTES + 1]);
            default -> respond(exchange, 200, "text/calendar", calendar);
        }
    }

    private static byte[] resource(String name) throws IOException {
        try (InputStream input = EcampusCalendarExportClientTest.class
                .getResourceAsStream(name)) {
            if (input == null) {
                throw new IOException("Missing test resource: " + name);
            }
            return input.readAllBytes();
        }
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
            HttpExchange exchange, int status, String contentType, byte[] body)
            throws IOException {
        exchange.getResponseHeaders().add("Content-Type", contentType);
        exchange.sendResponseHeaders(status, body.length);
        exchange.getResponseBody().write(body);
        exchange.close();
    }
}
