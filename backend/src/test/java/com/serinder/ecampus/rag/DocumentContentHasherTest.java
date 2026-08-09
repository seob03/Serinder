package com.serinder.ecampus.rag;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.net.URI;
import org.junit.jupiter.api.Test;

class DocumentContentHasherTest {
    private final DocumentContentHasher hasher = new DocumentContentHasher();

    @Test
    void changesWhenSearchableContentOrSourceChanges() {
        CollectedDocument original = document(
                "컴퓨터구조",
                "중간고사 안내",
                "시험 범위는 1장부터 5장입니다.",
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=20");
        String originalHash = hasher.hash(original);

        assertThat(hasher.hash(document(
                "운영체제", original.title(), original.body(), original.sourceUrl().toString())))
                .isNotEqualTo(originalHash);
        assertThat(hasher.hash(document(
                original.courseName(), "기말고사 안내", original.body(),
                original.sourceUrl().toString())))
                .isNotEqualTo(originalHash);
        assertThat(hasher.hash(document(
                original.courseName(), original.title(), "시험 범위가 변경되었습니다.",
                original.sourceUrl().toString())))
                .isNotEqualTo(originalHash);
        assertThat(hasher.hash(document(
                original.courseName(), original.title(), original.body(),
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=21")))
                .isNotEqualTo(originalHash);
    }

    @Test
    void changesWhenNoticePresentationHtmlChanges() {
        CollectedDocument original = documentWithHtml("<p><strong>공지</strong> 본문</p>");
        CollectedDocument reformatted = documentWithHtml("<p><em>공지</em> 본문</p>");

        assertThat(hasher.hash(reformatted)).isNotEqualTo(hasher.hash(original));
    }

    @Test
    void normalizesLineEndingsAndTrailingWhitespace() {
        CollectedDocument windows = document(
                "컴퓨터구조  ",
                "중간고사 안내\t",
                "첫째 줄  \r\n둘째 줄\t\r\n",
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=20");
        CollectedDocument unix = document(
                "컴퓨터구조",
                "중간고사 안내",
                "첫째 줄\n둘째 줄\n",
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=20");

        assertThat(hasher.hash(windows)).isEqualTo(hasher.hash(unix));
    }

    @Test
    void collectedDocumentRejectsMissingContentAndUnsafeUrls() {
        assertThatThrownBy(() -> document(
                "컴퓨터구조", " ", "본문",
                "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=1"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> document(
                "컴퓨터구조", "제목", "",
                "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=1"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> document(
                "컴퓨터구조", "제목", "본문", "file:///tmp/private.html"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    private CollectedDocument document(
            String courseName, String title, String body, String sourceUrl) {
        return new CollectedDocument(
                NOTICE,
                "article:20",
                "course:10",
                courseName,
                title,
                body,
                URI.create(sourceUrl));
    }

    private CollectedDocument documentWithHtml(String bodyHtml) {
        return new CollectedDocument(
                NOTICE,
                "article:20",
                "course:10",
                "컴퓨터구조",
                "중간고사 안내",
                "공지 본문",
                bodyHtml,
                URI.create("https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=20"));
    }
}
