package com.serinder.ecampus.rag;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.serinder.ecampus.EcampusHttpSession;
import com.serinder.ecampus.EcampusProperties;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;

class EcampusContentCollectorTest {
    private HttpServer ecampus;
    private HttpServer outside;
    private URI baseUri;
    private URI outsideUri;
    private final Set<String> requestedPaths = ConcurrentHashMap.newKeySet();
    private final Set<String> requestedTargets = ConcurrentHashMap.newKeySet();
    private final AtomicBoolean outsideRequested = new AtomicBoolean();
    private final AtomicBoolean dashboardFailure = new AtomicBoolean();
    private final AtomicReference<String> noticeReferer = new AtomicReference<>();
    private final AtomicReference<String> noticeUserAgent = new AtomicReference<>();
    private final AtomicReference<String> noticeAcceptLanguage = new AtomicReference<>();

    @BeforeEach
    void startServers() throws IOException {
        outside = HttpServer.create(new InetSocketAddress(0), 0);
        outside.createContext("/", exchange -> {
            outsideRequested.set(true);
            respond(exchange, 200, assignment("외부 자료", "수집되면 안 됩니다."));
        });
        outside.start();
        outsideUri = URI.create("http://localhost:" + outside.getAddress().getPort());

        ecampus = HttpServer.create(new InetSocketAddress(0), 0);
        ecampus.createContext("/", this::route);
        ecampus.start();
        baseUri = URI.create("http://localhost:" + ecampus.getAddress().getPort());
    }

    @AfterEach
    void stopServers() {
        ecampus.stop(0);
        outside.stop(0);
    }

    @Test
    void traversesSupportedDocumentsWithBoundedPartialFailure() {
        EcampusProperties properties = new EcampusProperties(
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
        EcampusContentCollector collector = new EcampusContentCollector(properties);
        Logger logger = (Logger) LoggerFactory.getLogger(EcampusContentCollector.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);

        ContentCollectionResult result;
        try {
            try (EcampusHttpSession session =
                    EcampusHttpSession.create(Duration.ofSeconds(2))) {
                result = collector.collect(session);
            }
        } finally {
            logger.detachAppender(appender);
            appender.stop();
        }

        assertThat(result.documents())
                .extracting(CollectedDocument::externalId)
                .containsExactlyInAnyOrder(
                        "ubboard:article:501:9001",
                        "ubboard:article:502:9101",
                        "assign:601",
                        "quiz:701",
                        "vod:801");
        assertThat(result.failures()).containsExactlyInAnyOrder(
                new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "ubboard:article:501:9002",
                        "FETCH_FAILED"),
                new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "ubboard:article:501:9004",
                        "NOTICE_TITLE"));
        assertThat(requestedPaths)
                .doesNotContain("/mod/resource/view.php", "/pluginfile.php/10/material.pdf");
        assertThat(requestedTargets)
                .doesNotContain(
                        "/mod/ubboard/view.php?id=1",
                        "/mod/ubboard/view.php?id=501",
                        "/mod/ubboard/view.php?id=502",
                        "/mod/ubboard/article.php?id=1&bwid=159892",
                        "/mod/assign/view.php?id=999");
        assertThat(requestedTargets)
                .contains(
                        "/mod/ubboard/my.php?type=notice&ls=15&page=1&lang=ko",
                        "/mod/ubboard/my.php?type=notice&ls=15&page=2&lang=ko");
        assertThat(outsideRequested).isFalse();
        assertThat(noticeReferer).hasValue(baseUri.resolve(
                "/mod/ubboard/my.php?type=notice&ls=15&page=1&lang=ko").toString());
        assertThat(noticeUserAgent.get())
                .startsWith("Mozilla/5.0")
                .contains("Chrome/151.0.0.0", "Serinder-eCampus-Connector/1.0");
        assertThat(noticeAcceptLanguage).hasValue("ko,en-US;q=0.9,en;q=0.8");
        String diagnostics = appender.list.stream()
                .map(ILoggingEvent::getFormattedMessage)
                .reduce((left, right) -> left + "\n" + right)
                .orElse("");
        assertThat(diagnostics)
                .contains("stage=course-discovery result=success courses=2")
                .contains(
                        "stage=course-activity-discovery result=success courseId=10 "
                                + "courseName='테스트 과목 A' directActivities=1")
                .contains(
                        "stage=course-activity-discovery result=success courseId=20 "
                                + "courseName='테스트 과목 B' directActivities=2")
                .contains(
                        "stage=notice-list-discovery result=success pages=2 notices=5")
                .contains("stage=activity-discovery result=success activities=8")
                .contains(
                        "stage=document-fetch result=failed sourceType=NOTICE "
                                + "externalId=ubboard:article:501:9002 courseId=10 "
                                + "courseName='테스트 과목 A' title='실패 공지' "
                                + "reason=FETCH_FAILED")
                .contains(
                        "stage=document-parse result=skipped sourceType=NOTICE "
                                + "externalId=ubboard:article:501:9003 courseId=10 "
                                + "courseName='테스트 과목 A' title='권한 없는 공지' "
                                + "reason=NOTICE_UNAVAILABLE")
                .contains(
                        "stage=document-parse result=failed sourceType=NOTICE "
                                + "externalId=ubboard:article:501:9004 courseId=10 "
                                + "courseName='테스트 과목 A' title='구조가 다른 공지' "
                                + "reason=NOTICE_TITLE pageTitle='로그인' "
                                + "ubboardViews=0 subjectHeadings=0 bodyNodes=0")
                .contains(
                        "stage=document-collection result=partial documents=5 failures=2 "
                                + "notices=2 assignments=1 quizzes=1 onlineLectures=1")
                .doesNotContain("private upstream body")
                .doesNotContain("공지 본문")
                .doesNotContain("과제 본문");
    }

    @Test
    void collectsOnlyNoticeListAndNoticeArticlesForQuickRefresh() {
        EcampusProperties properties = properties();
        EcampusContentCollector collector = new EcampusContentCollector(properties);

        ContentCollectionResult result;
        try (EcampusHttpSession session = EcampusHttpSession.create(Duration.ofSeconds(2))) {
            result = collector.collectNotices(session);
        }

        assertThat(result.documents())
                .extracting(CollectedDocument::externalId)
                .containsExactlyInAnyOrder(
                        "ubboard:article:501:9001",
                        "ubboard:article:502:9101");
        assertThat(result.documents())
                .extracting(CollectedDocument::sourceType)
                .containsOnly(EcampusSourceType.NOTICE);
        assertThat(result.failures()).containsExactlyInAnyOrder(
                new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "ubboard:article:501:9002",
                        "FETCH_FAILED"),
                new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "ubboard:article:501:9004",
                        "NOTICE_TITLE"));
        assertThat(requestedPaths)
                .contains("/mod/ubboard/my.php", "/mod/ubboard/article.php")
                .doesNotContain(
                        "/dashboard.php",
                        "/course/view.php",
                        "/mod/assign/view.php",
                        "/mod/quiz/view.php",
                        "/mod/vod/view.php");
    }

    @Test
    void discoversCourseIdsAndNamesFromDashboardWithoutTraversingCourses() {
        EcampusContentCollector collector = new EcampusContentCollector(properties());

        java.util.List<com.serinder.ecampus.rag.parser.EcampusCourseLink> courses;
        try (EcampusHttpSession session = EcampusHttpSession.create(Duration.ofSeconds(2))) {
            courses = collector.discoverCourses(session);
        }

        assertThat(courses).containsExactly(
                new com.serinder.ecampus.rag.parser.EcampusCourseLink(
                        "10", "테스트 과목 A", baseUri.resolve("/course/view.php?id=10")),
                new com.serinder.ecampus.rag.parser.EcampusCourseLink(
                        "20", "테스트 과목 B", baseUri.resolve("/course/view.php?id=20")));
        assertThat(requestedPaths)
                .containsExactly("/dashboard.php")
                .doesNotContain("/course/view.php");
        assertThat(requestedTargets).containsExactly("/dashboard.php?lang=ko");
    }

    @Test
    void wrapsDashboardHttpFailureAsCourseDiscoveryFailure() {
        dashboardFailure.set(true);
        EcampusContentCollector collector = new EcampusContentCollector(properties());

        try (EcampusHttpSession session = EcampusHttpSession.create(Duration.ofSeconds(2))) {
            assertThatThrownBy(() -> collector.discoverCourses(session))
                    .isInstanceOf(EcampusCourseDiscoveryException.class)
                    .hasMessage("DASHBOARD_FETCH_FAILED");
        }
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

    private void route(HttpExchange exchange) throws IOException {
        String path = exchange.getRequestURI().getPath();
        requestedPaths.add(path);
        requestedTargets.add(exchange.getRequestURI().toString());
        switch (path) {
            case "/dashboard.php" -> {
                if (dashboardFailure.get()) {
                    respond(exchange, 500, "dashboard unavailable");
                } else {
                    respond(exchange, 200, """
                            <a class="course-link" href="/course/view.php?id=10">테스트 과목 A</a>
                            <a class="course-link" href="/course/view.php?id=20">테스트 과목 B</a>
                            """);
                }
            }
            case "/course/view.php" -> {
                String query = exchange.getRequestURI().getQuery();
                if ("id=10".equals(query)) {
                    respond(exchange, 200, """
                            <nav><a href="/mod/ubboard/view.php?id=1">이용안내</a></nav>
                            <li class="activity ubboard modtype_ubboard">
                              <div class="activityinstance">
                                <a href="/mod/ubboard/view.php?id=501">공지사항</a>
                              </div>
                            </li>
                            <aside>
                              <a href="/mod/ubboard/article.php?id=1&amp;bwid=159892">
                                강좌 공통 영역의 관련 없는 공지
                              </a>
                            </aside>
                            <a href="/mod/assign/view.php?id=601">1차 과제</a>
                            <a href="/mod/resource/view.php?id=901">교안</a>
                            <a href="/pluginfile.php/10/material.pdf">PDF</a>
                            <a href="%s/mod/assign/view.php?id=999">외부 자료</a>
                            """.formatted(outsideUri));
                } else {
                    respond(exchange, 200, """
                            <li class="activity ubboard modtype_ubboard">
                              <a href="/mod/ubboard/view.php?id=502">공지사항</a>
                            </li>
                            <a href="/mod/quiz/view.php?id=701">2주차 퀴즈</a>
                            <a href="/mod/vod/view.php?id=801">3주차 온라인 강의</a>
                            """);
                }
            }
            case "/mod/ubboard/my.php" -> respond(
                    exchange,
                    200,
                    noticeListPage(exchange.getRequestURI().getQuery()));
            case "/mod/ubboard/article.php" -> {
                if (exchange.getRequestURI().getQuery().contains("9001")) {
                    noticeReferer.set(exchange.getRequestHeaders().getFirst("Referer"));
                    noticeUserAgent.set(exchange.getRequestHeaders().getFirst("User-Agent"));
                    noticeAcceptLanguage.set(
                            exchange.getRequestHeaders().getFirst("Accept-Language"));
                }
                if (exchange.getRequestURI().getQuery().contains("9002")) {
                    respond(exchange, 500, "private upstream body");
                } else if (exchange.getRequestURI().getQuery().contains("9003")) {
                    respond(exchange, 200, """
                            <main role="main">
                              <div class="alert">게시물을 볼 수 있는 권한이 없습니다.</div>
                            </main>
                            """);
                } else if (exchange.getRequestURI().getQuery().contains("9004")) {
                    respond(exchange, 200, """
                            <html><head><title>로그인</title></head>
                            <body><form id="login"><input name="username"></form></body></html>
                            """);
                } else {
                    respond(exchange, 200, ubboard("정상 공지", "공지 본문"));
                }
            }
            case "/mod/assign/view.php" ->
                    respond(exchange, 200, assignment("1차 과제", "과제 본문"));
            case "/mod/quiz/view.php" ->
                    respond(exchange, 200, quiz("2주차 퀴즈", "퀴즈 본문"));
            case "/mod/vod/view.php" ->
                    respond(exchange, 200, vod("출석 인정 기간", "2026-09-10까지"));
            default -> respond(exchange, 404, "not found");
        }
    }

    private String noticeListPage(String query) {
        String rows;
        String page;
        if (query != null && query.contains("page=2")) {
            page = "2";
            rows = noticeRow(
                    "테스트 과목 B", "502", "9101", "두 번째 공지", "조교", "2026-08-02");
        } else {
            page = "1";
            rows = String.join("\n",
                    noticeRow("테스트 과목 A", "501", "9001", "정상 공지", "교수 A", "2026-08-01"),
                    noticeRow("테스트 과목 A", "501", "9002", "실패 공지", "교수 A", "2026-08-01"),
                    noticeRow("테스트 과목 A", "501", "9003", "권한 없는 공지", "교수 A", "2026-08-01"),
                    noticeRow("테스트 과목 A", "501", "9004", "구조가 다른 공지", "교수 A", "2026-08-01"));
        }
        return """
                <select name="mc">
                  <option value="10">테스트 과목 A</option>
                  <option value="20">테스트 과목 B</option>
                </select>
                <div>전체 페이지 : %s / 2</div>
                <table class="ubboard_table"><tbody>%s</tbody></table>
                """.formatted(page, rows);
    }

    private String noticeRow(
            String courseName,
            String boardId,
            String articleId,
            String title,
            String author,
            String publishedDate) {
        return """
                <tr>
                  <td>1</td>
                  <td><a href="/mod/ubboard/article.php?ls=15&amp;id=%s&amp;bwid=%s">
                    <strong>[%s]</strong> %s
                  </a></td>
                  <td>%s</td><td>%s</td><td>0</td>
                </tr>
                """.formatted(boardId, articleId, courseName, title, author, publishedDate);
    }

    private String ubboard(String title, String body) {
        return """
                <main role="main"><div class="ubboard_view">
                  <div class="subject"><h3>%s</h3></div>
                  <div class="content"><div class="text_to_html">%s</div></div>
                </div></main>
                """.formatted(title, body);
    }

    private String assignment(String title, String body) {
        return """
                <div class="page-header-headings"><h1>%s</h1></div>
                <main role="main"><div class="activity-description">%s</div></main>
                """.formatted(title, body);
    }

    private String quiz(String title, String body) {
        return """
                <div class="page-header-headings"><h1>%s</h1></div>
                <main role="main"><div class="quizinfo">%s</div></main>
                """.formatted(title, body);
    }

    private String vod(String label, String value) {
        return """
                <main role="main"><div class="box vod_info">
                  <span class="vod_info">%s</span>
                  <span class="vod_info_value">%s</span>
                </div></main>
                """.formatted(label, value);
    }

    private static void respond(
            HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "text/html; charset=UTF-8");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }
}
