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
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;

class EcampusCalendarExportClientTest {
    private enum Mode {
        SUCCESS,
        LOGIN_REDIRECT,
        MISSING_FORM,
        CROSS_ORIGIN_ACTION,
        NON_CALENDAR,
        TOO_LARGE,
        INVALID_FINAL_PATH,
        MISSING_AUTHTOKEN,
        MISSING_USERID,
        BLANK_USERID,
        BLANK_AUTHTOKEN,
        WRONG_PRESET_WHAT,
        WRONG_PRESET_TIME,
        DUPLICATE_USERID,
        DUPLICATE_AUTHTOKEN,
        DUPLICATE_PRESET_WHAT,
        DUPLICATE_PRESET_TIME,
        CROSS_ORIGIN,
        CROSS_ORIGIN_307,
        CROSS_ORIGIN_308,
        CROSS_ORIGIN_AFTER_SAFE_REDIRECT,
        REDIRECT_LOOP,
        DIFFERENT_PORT,
        USER_INFO,
        FRAGMENT
    }

    private static final int MAX_BYTES = 5 * 1024 * 1024;

    private HttpServer server;
    private HttpServer alternateServer;
    private URI baseUri;
    private EcampusProperties properties;
    private byte[] exportPage;
    private byte[] calendar;
    private final AtomicReference<Mode> mode = new AtomicReference<>(Mode.SUCCESS);
    private final AtomicReference<Map<String, String>> submittedForm =
            new AtomicReference<>(Map.of());
    private final AtomicInteger exportPageGets = new AtomicInteger();
    private final AtomicInteger exportPosts = new AtomicInteger();
    private final AtomicInteger exportRedirectTargetHits = new AtomicInteger();
    private final AtomicInteger redirectHopHits = new AtomicInteger();

    @BeforeEach
    void startServer() throws IOException {
        exportPage = resource("/ecampus/calendar-export.html");
        calendar = resource("/ecampus/calendar-export.ics");

        server = HttpServer.create(new InetSocketAddress(0), 0);
        server.createContext("/calendar/export.php", this::handleExport);
        server.createContext("/calendar/export_execute.php", this::handleExportExecute);
        server.createContext("/calendar/other.php", this::handleExportExecute);
        server.createContext("/calendar/redirect-hop", this::handleRedirectHop);
        server.createContext("/calendar/redirect-loop", this::handleRedirectLoop);
        server.createContext("/login", exchange ->
                respond(exchange, 200, "text/html", "<form id=\"login\"></form>".getBytes()));
        server.start();

        alternateServer = HttpServer.create(new InetSocketAddress(0), 0);
        alternateServer.createContext("/calendar/export_execute.php", this::handleExportExecute);
        alternateServer.start();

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
        if (alternateServer != null) {
            alternateServer.stop(0);
        }
        if (server != null) {
            server.stop(0);
        }
    }

    @Test
    void submitsMoodleExportFormAndReturnsIcsAndSubscriptionUrl() {
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        try (EcampusHttpSession session =
                EcampusHttpSession.create(properties.connectTimeout())) {
            EcampusCalendarExport result = client.download(session);

            assertThat(new String(result.content(), StandardCharsets.UTF_8))
                    .startsWith("BEGIN:VCALENDAR")
                    .contains("UID:fake-event-1@ecampus.example");
            assertThat(result.subscriptionUrl().getPath())
                    .isEqualTo("/calendar/export_execute.php");
            assertThat(result.subscriptionUrl().getRawQuery())
                    .contains(
                            "authtoken=fake-token",
                            "preset_what=all",
                            "preset_time=custom");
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
    void rejectsCrossOriginRedirectBeforeSendingRequestToTarget() {
        mode.set(Mode.CROSS_ORIGIN);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_URL_INVALID");

        assertThat(exportRedirectTargetHits.get()).isZero();
    }

    @ParameterizedTest
    @MethodSource("crossOriginPostPreservingRedirectModes")
    void rejectsCrossOriginPostPreservingRedirectBeforeSendingRequestToTarget(
            Mode redirectMode) {
        mode.set(redirectMode);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_URL_INVALID");

        assertThat(exportRedirectTargetHits.get()).isZero();
    }

    @Test
    void validatesEveryRedirectLocationBeforeFollowingIt() {
        mode.set(Mode.CROSS_ORIGIN_AFTER_SAFE_REDIRECT);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_URL_INVALID");

        assertThat(redirectHopHits.get()).isEqualTo(1);
        assertThat(exportRedirectTargetHits.get()).isZero();
    }

    @Test
    void rejectsRedirectChainThatExceedsLimit() {
        mode.set(Mode.REDIRECT_LOOP);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_URL_INVALID");

        assertThat(redirectHopHits.get()).isBetween(1, 5);
    }

    @Test
    void rejectsResponseOverFiveMegabytes() {
        mode.set(Mode.TOO_LARGE);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_TOO_LARGE");
    }

    @ParameterizedTest
    @MethodSource("invalidFinalExportModes")
    void rejectsInvalidFinalExportUrl(Mode invalidMode) {
        mode.set(invalidMode);
        EcampusCalendarExportClient client = new EcampusCalendarExportClient(properties);

        assertDownloadFails(client, "ECAMPUS_EXPORT_URL_INVALID");
    }

    @Test
    void defensivelyCopiesExportContent() {
        byte[] original = {'A'};
        EcampusCalendarExport export = new EcampusCalendarExport(
                original, URI.create("https://example.test/calendar/export_execute.php"));

        original[0] = 'B';
        byte[] returned = export.content();
        returned[0] = 'C';

        assertThat(export.content()).containsExactly((byte) 'A');
    }

    private static Stream<Arguments> invalidFinalExportModes() {
        return Stream.of(
                Arguments.of(Mode.INVALID_FINAL_PATH),
                Arguments.of(Mode.MISSING_AUTHTOKEN),
                Arguments.of(Mode.MISSING_USERID),
                Arguments.of(Mode.BLANK_USERID),
                Arguments.of(Mode.BLANK_AUTHTOKEN),
                Arguments.of(Mode.WRONG_PRESET_WHAT),
                Arguments.of(Mode.WRONG_PRESET_TIME),
                Arguments.of(Mode.DUPLICATE_USERID),
                Arguments.of(Mode.DUPLICATE_AUTHTOKEN),
                Arguments.of(Mode.DUPLICATE_PRESET_WHAT),
                Arguments.of(Mode.DUPLICATE_PRESET_TIME),
                Arguments.of(Mode.CROSS_ORIGIN),
                Arguments.of(Mode.DIFFERENT_PORT),
                Arguments.of(Mode.USER_INFO),
                Arguments.of(Mode.FRAGMENT));
    }

    private static Stream<Arguments> crossOriginPostPreservingRedirectModes() {
        return Stream.of(
                Arguments.of(Mode.CROSS_ORIGIN_307),
                Arguments.of(Mode.CROSS_ORIGIN_308));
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
        redirect(exchange, redirectStatus(mode.get()), exportExecutionPath(mode.get()));
    }

    private void handleExportExecute(HttpExchange exchange) throws IOException {
        exportRedirectTargetHits.incrementAndGet();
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

    private void handleRedirectHop(HttpExchange exchange) throws IOException {
        redirectHopHits.incrementAndGet();
        redirect(exchange, 303, crossOriginExecutionUrl());
    }

    private void handleRedirectLoop(HttpExchange exchange) throws IOException {
        redirectHopHits.incrementAndGet();
        redirect(exchange, 303, "/calendar/redirect-loop");
    }

    private static int redirectStatus(Mode exportMode) {
        return switch (exportMode) {
            case CROSS_ORIGIN_307 -> 307;
            case CROSS_ORIGIN_308 -> 308;
            default -> 303;
        };
    }

    private String exportExecutionPath(Mode exportMode) {
        return switch (exportMode) {
            case INVALID_FINAL_PATH -> "/calendar/other.php?userid=169005&authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom";
            case MISSING_AUTHTOKEN -> "/calendar/export_execute.php?userid=169005"
                    + "&preset_what=all&preset_time=custom";
            case MISSING_USERID -> "/calendar/export_execute.php?authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom";
            case BLANK_USERID -> "/calendar/export_execute.php?userid=%20&authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom";
            case BLANK_AUTHTOKEN -> "/calendar/export_execute.php?userid=169005&authtoken=%20"
                    + "&preset_what=all&preset_time=custom";
            case WRONG_PRESET_WHAT -> "/calendar/export_execute.php?userid=169005"
                    + "&authtoken=fake-token&preset_what=categories&preset_time=custom";
            case WRONG_PRESET_TIME -> "/calendar/export_execute.php?userid=169005"
                    + "&authtoken=fake-token&preset_what=all&preset_time=recentupcoming";
            case DUPLICATE_USERID -> "/calendar/export_execute.php?userid=169005&userid=other"
                    + "&authtoken=fake-token&preset_what=all&preset_time=custom";
            case DUPLICATE_AUTHTOKEN -> "/calendar/export_execute.php?userid=169005"
                    + "&authtoken=fake-token&authtoken=other-token"
                    + "&preset_what=all&preset_time=custom";
            case DUPLICATE_PRESET_WHAT -> "/calendar/export_execute.php?userid=169005"
                    + "&authtoken=fake-token&preset_what=all&preset_what=categories"
                    + "&preset_time=custom";
            case DUPLICATE_PRESET_TIME -> "/calendar/export_execute.php?userid=169005"
                    + "&authtoken=fake-token&preset_what=all"
                    + "&preset_time=custom&preset_time=recentupcoming";
            case CROSS_ORIGIN, CROSS_ORIGIN_307, CROSS_ORIGIN_308 ->
                    crossOriginExecutionUrl();
            case CROSS_ORIGIN_AFTER_SAFE_REDIRECT -> "/calendar/redirect-hop";
            case REDIRECT_LOOP -> "/calendar/redirect-loop";
            case DIFFERENT_PORT -> "http://localhost:" + alternateServer.getAddress().getPort()
                    + "/calendar/export_execute.php?userid=169005&authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom";
            case USER_INFO -> "http://fake-user@localhost:" + server.getAddress().getPort()
                    + "/calendar/export_execute.php?userid=169005&authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom";
            case FRAGMENT -> "/calendar/export_execute.php?userid=169005&authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom#fake-fragment";
            default -> "/calendar/export_execute.php?userid=169005&authtoken=fake-token"
                    + "&preset_what=all&preset_time=custom";
        };
    }

    private String crossOriginExecutionUrl() {
        return "http://127.0.0.1:" + server.getAddress().getPort()
                + "/calendar/export_execute.php?userid=169005&authtoken=fake-token"
                + "&preset_what=all&preset_time=custom";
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

    private static void redirect(HttpExchange exchange, int status, String location)
            throws IOException {
        exchange.getResponseHeaders().add("Location", location);
        exchange.sendResponseHeaders(status, -1);
        exchange.close();
    }
}
