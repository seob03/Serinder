package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;
import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class EcampusNoticeListParserTest {
    private final EcampusNoticeListParser parser = new EcampusNoticeListParser();

    @Test
    void parsesNoticeRowsWithCourseMetadataAndPagination() {
        URI pageUri = URI.create(
                "https://ecampus.sejong.ac.kr/mod/ubboard/my.php?type=notice&ls=15&page=1");
        String html = """
                <form method="get">
                  <select name="mc">
                    <option value="">전체</option>
                    <option value="31057">[학부생 의무교육] 폭력예방교육 (SVP-2026-UG)</option>
                    <option value="31056">[2026-1] 온라인학습법특강 (LEARNING-01)</option>
                  </select>
                </form>
                <div class="ubboard_container">
                  <span>전체 게시물수 : 16</span>
                  <span>전체 페이지 : 1 / 2</span>
                  <table class="ubboard_table table">
                    <thead><tr><th>번호</th><th>제목</th><th>작성자</th><th>작성일</th><th>조회수</th></tr></thead>
                    <tbody>
                      <tr>
                        <td class="tcenter">16</td>
                        <td>
                          <a href="/mod/ubboard/article.php?ls=15&amp;id=329690&amp;bwid=161699">
                            <strong>[[학부생 의무교육] 폭력예방교육 (SVP-2026-UG)]</strong>
                            필수 이수 안내
                          </a>
                        </td>
                        <td class="tcenter">인권성평등센터 관리자</td>
                        <td class="tcenter">2026-04-07</td>
                        <td class="tcenter">2280</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                """;

        EcampusNoticeListPage result = parser.parse(html, pageUri);

        assertThat(result.currentPage()).isEqualTo(1);
        assertThat(result.totalPages()).isEqualTo(2);
        assertThat(result.notices()).singleElement().satisfies(notice -> {
            assertThat(notice.sourceType()).isEqualTo(NOTICE);
            assertThat(notice.externalId()).isEqualTo("ubboard:article:329690:161699");
            assertThat(notice.externalCourseId()).isEqualTo("31057");
            assertThat(notice.courseName())
                    .isEqualTo("[학부생 의무교육] 폭력예방교육 (SVP-2026-UG)");
            assertThat(notice.title()).isEqualTo("필수 이수 안내");
            assertThat(notice.author()).isEqualTo("인권성평등센터 관리자");
            assertThat(notice.publishedAt())
                    .isEqualTo(Instant.parse("2026-04-06T15:00:00Z"));
            assertThat(notice.sourceUrl()).isEqualTo(URI.create(
                    "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?ls=15&id=329690&bwid=161699"));
            assertThat(notice.referrerUrl()).isEqualTo(pageUri);
        });
    }

    @Test
    void ignoresRowsThatCannotBeMappedToAnEnrolledCourse() {
        URI pageUri = URI.create("https://ecampus.sejong.ac.kr/mod/ubboard/my.php");
        String html = """
                <select name="mc"><option value="31057">수강 중인 강좌</option></select>
                <div>전체 페이지 : 1 / 1</div>
                <table class="ubboard_table"><tbody><tr>
                  <td>1</td>
                  <td><a href="/mod/ubboard/article.php?id=1&amp;bwid=2">
                    <strong>[접근할 수 없는 강좌]</strong> 관련 없는 공지
                  </a></td>
                  <td>관리자</td><td>2026-08-01</td><td>0</td>
                </tr></tbody></table>
                """;

        EcampusNoticeListPage result = parser.parse(html, pageUri);

        assertThat(result.notices()).isEmpty();
    }
}
