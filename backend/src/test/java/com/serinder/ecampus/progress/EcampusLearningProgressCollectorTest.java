package com.serinder.ecampus.progress;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.serinder.ecampus.EcampusHttpSession;
import com.serinder.ecampus.EcampusProperties;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class EcampusLearningProgressCollectorTest {
    private HttpServer server;
    private URI baseUri;
    private byte[] dashboard;
    private final List<Map<String, String>> requests = new CopyOnWriteArrayList<>();
    private final List<String> requestedWith = new CopyOnWriteArrayList<>();

    @BeforeEach
    void startServer() throws IOException {
        try (InputStream input = getClass().getResourceAsStream(
                "/ecampus/dashboard-learning-progress.html")) {
            dashboard = input.readAllBytes();
        }
        server = HttpServer.create(new InetSocketAddress(0), 0);
        server.createContext("/dashboard.php", exchange -> respond(
                exchange, 200, "text/html", dashboard));
        server.createContext("/theme/coursemosv2/action.php", this::respondWithProgress);
        server.start();
        baseUri = URI.create("http://localhost:" + server.getAddress().getPort());
    }

    @AfterEach
    void stopServer() {
        server.stop(0);
    }

    @Test
    void collectsEveryVideoCourseUsingTheDashboardAjaxContract() {
        EcampusLearningProgressCollector collector = new EcampusLearningProgressCollector(
                properties(), new ObjectMapper());

        List<EcampusLearningProgress> result;
        try (EcampusHttpSession session = EcampusHttpSession.create(Duration.ofSeconds(2))) {
            result = collector.collect(session);
        }

        assertThat(result).containsExactly(
                new EcampusLearningProgress("10", "테스트 과목 A (0010)", 28.6, 28.6),
                new EcampusLearningProgress("20", "테스트 과목 B (0020)", 14.3, 28.6));
        assertThat(requests).hasSize(2).allSatisfy(form -> assertThat(form)
                .containsEntry("type", "dahsboard-my-activity")
                .containsEntry("is_course_avg", "1")
                .containsEntry("selectType", "vod")
                .containsEntry("sesskey", "progress-session-key"));
        assertThat(requests).extracting(form -> form.get("courseid"))
                .containsExactly("10", "20");
        assertThat(requestedWith).containsOnly("XMLHttpRequest");
    }

    private void respondWithProgress(HttpExchange exchange) throws IOException {
        Map<String, String> form = parseForm(new String(
                exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
        requests.add(form);
        requestedWith.add(exchange.getRequestHeaders().getFirst("X-Requested-With"));
        String myRate = "10".equals(form.get("courseid")) ? "28.6%" : "14.3%";
        String payload = """
                {"code":"100","html":"<div></div>","chartData":{
                  "courseData":"{\\"columns\\":[\\"학습\\",\\"미학습\\"],\\"values\\":[28.6,71.4],\\"percent\\":\\"%s\\"}",
                  "activityData":"{\\"columns\\":[\\"고학습\\",\\"평균\\",\\"저학습\\"],\\"values\\":[28.6,25.0,0]}",
                  "chartrate_id":"rate","chartave_id":"average"
                }}
                """.formatted(myRate);
        respond(exchange, 200, "application/json", payload.getBytes(StandardCharsets.UTF_8));
    }

    private EcampusProperties properties() {
        return new EcampusProperties(
                baseUri.resolve("/portal"),
                baseUri.resolve("/login"),
                "",
                baseUri.resolve("/portal"),
                baseUri.resolve("/sso"),
                baseUri.resolve("/calendar/export.php"),
                baseUri.resolve("/dashboard.php"),
                Duration.ofSeconds(2),
                Duration.ofSeconds(2),
                64 * 1024);
    }

    private static Map<String, String> parseForm(String body) {
        Map<String, String> fields = new LinkedHashMap<>();
        for (String part : body.split("&")) {
            String[] pair = part.split("=", 2);
            fields.put(decode(pair[0]), pair.length == 2 ? decode(pair[1]) : "");
        }
        return fields;
    }

    private static String decode(String value) {
        return URLDecoder.decode(value, StandardCharsets.UTF_8);
    }

    private static void respond(
            HttpExchange exchange, int status, String contentType, byte[] body)
            throws IOException {
        exchange.getResponseHeaders().set("Content-Type", contentType + "; charset=UTF-8");
        exchange.sendResponseHeaders(status, body.length);
        exchange.getResponseBody().write(body);
        exchange.close();
    }
}
