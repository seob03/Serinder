package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.ASSIGNMENT;
import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;
import static com.serinder.ecampus.rag.EcampusSourceType.ONLINE_LECTURE;
import static com.serinder.ecampus.rag.EcampusSourceType.QUIZ;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.serinder.ecampus.rag.CollectedDocument;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;

class EcampusDocumentParserTest {
    private static final URI COURSE_PAGE =
            URI.create("https://ecampus.sejong.ac.kr/course/view.php?id=10");
    private final EcampusCourseParser courseParser = new EcampusCourseParser();

    @Test
    void discoversCoursesAndSupportedActivitiesOnly() {
        String html = fixture("course-page.html");

        List<EcampusCourseLink> courses = courseParser.parseCourseLinks(html, COURSE_PAGE);
        List<EcampusActivityLink> activities = courseParser.parseActivityLinks(
                html, COURSE_PAGE, "10", "테스트 컴퓨터구조");

        assertThat(courses).containsExactly(new EcampusCourseLink(
                "10",
                "테스트 컴퓨터구조",
                URI.create("https://ecampus.sejong.ac.kr/course/view.php?id=10")));
        assertThat(activities)
                .extracting(EcampusActivityLink::sourceType)
                .containsExactly(ASSIGNMENT, QUIZ, ONLINE_LECTURE);
        assertThat(activities)
                .extracting(EcampusActivityLink::externalId)
                .containsExactly(
                        "assign:601",
                        "quiz:701",
                        "vod:801");
        assertThat(activities)
                .extracting(link -> link.sourceUrl().getPath())
                .doesNotContain(
                        "/mod/resource/view.php",
                        "/pluginfile.php/10/material.pdf");
    }

    @Test
    void preservesDashboardCourseMetadataNeededForCalendarMatching() {
        String html = """
                <a href="/course/view.php?id=32377">
                  <span class="course-title">
                    Capstone디자인(산학협력프로젝트) (009960-001) (2학기)
                    009960-001 / 한동일 / 임태진
                  </span>
                </a>
                <a href="/course/view.php?id=34832">
                  <span class="course-title">
                    동양고전강독2 (008932(001)-008932(002)()-008932(003))
                    (2학기) 008932-001 / 임홍태
                  </span>
                </a>
                """;

        List<EcampusCourseLink> courses = courseParser.parseCourseLinks(html, COURSE_PAGE);

        assertThat(courses)
                .extracting(EcampusCourseLink::courseName)
                .containsExactly(
                        "Capstone디자인(산학협력프로젝트) (009960-001) (2학기) "
                                + "009960-001 / 한동일 / 임태진",
                        "동양고전강독2 (008932(001)-008932(002)()-008932(003)) "
                                + "(2학기) 008932-001 / 임홍태");
    }

    @Test
    void parsesUbboardArticleWithoutAttachmentsOrPageChrome() {
        EcampusActivityLink activity = activity(
                NOTICE,
                "ubboard:article:501:9001",
                "중간고사 안내",
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=501&bwid=9001");

        CollectedDocument document = new UbboardDocumentParser().parse(
                fixture("ubboard-article.html"), activity);

        assertThat(document.title()).isEqualTo("중간고사 안내");
        assertThat(document.body())
                .contains("시험 범위는 1장부터 5장입니다.", "시험실은 추후 공지합니다.",
                        "준비물: 학생증", "강좌로 이동")
                .doesNotContain("<strong>", "첨부 파일 내용", "doNotIndex", "테스트 교수");
        assertThat(document.bodyHtml())
                .contains("<strong>시험 범위</strong>", "<ul>", "<li>준비물: 학생증</li>")
                .contains("href=\"https://ecampus.sejong.ac.kr/course/view.php?id=10\"")
                .doesNotContain("onclick", "stealSession", "script", "attachments", "pluginfile");
        assertThat(document.author()).isEqualTo("테스트 교수");
        assertThat(document.publishedAt())
                .isEqualTo(Instant.parse("2026-04-07T08:18:00Z"));
        assertThat(document.sourceUrl()).isEqualTo(activity.sourceUrl());
    }

    @Test
    void marksPermissionDeniedUbboardArticleAsUnavailable() {
        EcampusActivityLink activity = activity(
                NOTICE,
                "ubboard:article:501:9003",
                "권한 없는 공지",
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=501&bwid=9003");

        assertThatThrownBy(() -> new UbboardDocumentParser().parse(
                """
                        <main role="main">
                          <div class="alert">게시물을 볼 수 있는 권한이 없습니다.</div>
                        </main>
                        """,
                activity))
                .isInstanceOf(EcampusDocumentParsingException.class)
                .hasMessageContaining("NOTICE_UNAVAILABLE");
    }

    @Test
    void parsesAssignmentQuizAndOnlineLectureVisibleDescriptions() {
        CollectedDocument assignment = new AssignmentDocumentParser().parse(
                fixture("assignment-view.html"),
                activity(ASSIGNMENT, "assign:601", "1차 과제",
                        "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=601"));
        CollectedDocument quiz = new QuizDocumentParser().parse(
                fixture("quiz-view.html"),
                activity(QUIZ, "quiz:701", "2주차 퀴즈",
                        "https://ecampus.sejong.ac.kr/mod/quiz/view.php?id=701"));
        CollectedDocument vod = new OnlineLectureDocumentParser().parse(
                fixture("online-lecture-view.html"),
                activity(ONLINE_LECTURE, "vod:801", "3주차 온라인 강의",
                        "https://ecampus.sejong.ac.kr/mod/vod/view.php?id=801"));

        assertThat(assignment.body())
                .isEqualTo("구현 결과와 보고서를 제출하세요.")
                .doesNotContain("과제 양식");
        assertThat(quiz.body())
                .contains("응시 가능 시간은 20분입니다.", "총 10문항입니다.")
                .doesNotContain("바로 응시");
        assertThat(vod.body())
                .contains("출석 인정 기간", "2026-09-10 23:59까지", "학습 상태", "미완료")
                .doesNotContain("player.php");
    }

    @Test
    void rejectsMissingRequiredContentInsteadOfIndexingWholePage() {
        EcampusActivityLink activity = activity(
                ASSIGNMENT,
                "assign:999",
                "빈 과제",
                "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=999");

        assertThatThrownBy(() -> new AssignmentDocumentParser().parse(
                "<html><body><nav>개인 메뉴</nav><main role='main'></main></body></html>",
                activity))
                .isInstanceOf(EcampusDocumentParsingException.class)
                .hasMessageContaining("ASSIGNMENT_BODY");
    }

    private EcampusActivityLink activity(
            com.serinder.ecampus.rag.EcampusSourceType sourceType,
            String externalId,
            String title,
            String url) {
        return new EcampusActivityLink(
                sourceType,
                externalId,
                "10",
                "테스트 컴퓨터구조",
                title,
                URI.create(url));
    }

    private String fixture(String name) {
        try (InputStream input = getClass().getResourceAsStream("/ecampus/" + name)) {
            if (input == null) {
                throw new IllegalArgumentException("fixture not found: " + name);
            }
            return new String(input.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException exception) {
            throw new IllegalStateException("failed to read fixture: " + name, exception);
        }
    }
}
