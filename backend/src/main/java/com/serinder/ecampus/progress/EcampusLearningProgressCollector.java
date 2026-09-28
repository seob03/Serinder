package com.serinder.ecampus.progress;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.serinder.ecampus.EcampusHttpException;
import com.serinder.ecampus.EcampusHttpSession;
import com.serinder.ecampus.EcampusProperties;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.OptionalDouble;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.springframework.stereotype.Component;

@Component
public final class EcampusLearningProgressCollector {
    private static final int MAX_COURSES = 100;
    private static final Pattern SESSKEY = Pattern.compile(
            "[\\\"']sesskey[\\\"']\\s*:\\s*[\\\"']([^\\\"']+)[\\\"']");
    private static final String USER_AGENT =
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    + "AppleWebKit/537.36 (KHTML, like Gecko) "
                    + "Chrome/151.0.0.0 Safari/537.36 "
                    + "Serinder-eCampus-Connector/1.0";

    private final EcampusProperties properties;
    private final ObjectMapper objectMapper;

    public EcampusLearningProgressCollector(
            EcampusProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public List<EcampusLearningProgress> collect(EcampusHttpSession session) {
        URI dashboardUrl = koreanDashboardUrl();
        String dashboardHtml = fetchDashboard(session, dashboardUrl);
        Document dashboard = Jsoup.parse(dashboardHtml, dashboardUrl.toString());
        Element courseSelect = videoCourseSelect(dashboard);
        String selectType = courseSelect.attr("data-type").strip();
        String sesskey = sesskey(dashboardHtml);
        URI actionUrl = properties.dashboardUrl().resolve("/theme/coursemosv2/action.php");
        List<EcampusLearningProgress> result = new ArrayList<>();

        for (Element option : courseSelect.select("option[value]")) {
            String courseId = option.attr("value").strip();
            String courseName = option.text().strip();
            if (courseId.isEmpty() || courseName.isEmpty()) {
                continue;
            }
            parseProgress(requestProgress(
                    session, actionUrl, dashboardUrl, sesskey, selectType, courseId))
                    .map(rates -> new EcampusLearningProgress(
                            courseId, courseName, rates.myRate(), rates.highRate()))
                    .ifPresent(result::add);
            if (result.size() >= MAX_COURSES) {
                break;
            }
        }
        return List.copyOf(result);
    }

    private String fetchDashboard(EcampusHttpSession session, URI dashboardUrl) {
        HttpRequest request = HttpRequest.newBuilder(dashboardUrl)
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .header("Accept-Language", "ko,en-US;q=0.9,en;q=0.8")
                .header("User-Agent", USER_AGENT)
                .GET()
                .build();
        HttpResponse<String> response = session.requireSuccess(
                request,
                HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8),
                "ECAMPUS_LEARNING_PROGRESS_DASHBOARD_FAILED");
        return bounded(response.body());
    }

    private String requestProgress(
            EcampusHttpSession session,
            URI actionUrl,
            URI dashboardUrl,
            String sesskey,
            String selectType,
            String courseId) {
        String body = formField("type", "dahsboard-my-activity")
                + "&" + formField("courseid", courseId)
                + "&" + formField("is_course_avg", "1")
                + "&" + formField("selectType", selectType)
                + "&" + formField("sesskey", sesskey);
        HttpRequest request = HttpRequest.newBuilder(actionUrl)
                .timeout(properties.requestTimeout())
                .header("Accept", "application/json, text/javascript, */*; q=0.01")
                .header("Accept-Language", "ko,en-US;q=0.9,en;q=0.8")
                .header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
                .header("Referer", dashboardUrl.toString())
                .header("User-Agent", USER_AGENT)
                .header("X-Requested-With", "XMLHttpRequest")
                .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8))
                .build();
        HttpResponse<String> response = session.requireSuccess(
                request,
                HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8),
                "ECAMPUS_LEARNING_PROGRESS_FETCH_FAILED");
        return bounded(response.body());
    }

    private java.util.Optional<Rates> parseProgress(String responseBody) {
        try {
            JsonNode root = objectMapper.readTree(responseBody);
            if (!"100".equals(root.path("code").asText())) {
                return java.util.Optional.empty();
            }
            JsonNode chartData = root.path("chartData");
            JsonNode courseData = embeddedJson(chartData.get("courseData"));
            JsonNode activityData = embeddedJson(chartData.get("activityData"));
            OptionalDouble myRate = percent(courseData.get("percent"));
            if (myRate.isEmpty()) {
                myRate = valueAt(courseData.path("values"), 0);
            }
            OptionalDouble highRate = labeledValue(activityData, "고학습");
            if (myRate.isEmpty() || highRate.isEmpty()) {
                return java.util.Optional.empty();
            }
            return java.util.Optional.of(new Rates(myRate.getAsDouble(), highRate.getAsDouble()));
        } catch (JsonProcessingException exception) {
            throw new EcampusHttpException(
                    "ECAMPUS_LEARNING_PROGRESS_RESPONSE_INVALID", exception);
        }
    }

    private JsonNode embeddedJson(JsonNode value) throws JsonProcessingException {
        if (value == null || value.isNull() || value.isMissingNode()) {
            return objectMapper.createObjectNode();
        }
        return value.isTextual() ? objectMapper.readTree(value.asText()) : value;
    }

    private static OptionalDouble labeledValue(JsonNode data, String label) {
        JsonNode columns = data.path("columns");
        JsonNode values = data.path("values");
        for (int index = 0; index < columns.size(); index++) {
            if (columns.path(index).asText().contains(label)) {
                return valueAt(values, index);
            }
        }
        return OptionalDouble.empty();
    }

    private static OptionalDouble valueAt(JsonNode values, int index) {
        return index < values.size() ? percent(values.path(index)) : OptionalDouble.empty();
    }

    private static OptionalDouble percent(JsonNode value) {
        if (value == null || value.isMissingNode() || value.isNull()) {
            return OptionalDouble.empty();
        }
        if (value.isNumber()) {
            double number = value.asDouble();
            return Double.isFinite(number) && number >= 0
                    ? OptionalDouble.of(number)
                    : OptionalDouble.empty();
        }
        String normalized = value.asText().replace("%", "").strip();
        try {
            double number = Double.parseDouble(normalized);
            return Double.isFinite(number) && number >= 0
                    ? OptionalDouble.of(number)
                    : OptionalDouble.empty();
        } catch (NumberFormatException ignored) {
            return OptionalDouble.empty();
        }
    }

    private static Element videoCourseSelect(Document dashboard) {
        for (Element select : dashboard.select(
                ".my-activity .form-control-my-activity-course[data-type]")) {
            Element box = select.closest(".dashboard-box");
            if (box != null && box.text().contains("동영상 학습현황")) {
                return select;
            }
        }
        throw new EcampusHttpException("ECAMPUS_LEARNING_PROGRESS_SELECT_MISSING");
    }

    private static String sesskey(String html) {
        Matcher matcher = SESSKEY.matcher(html);
        if (!matcher.find() || matcher.group(1).isBlank()) {
            throw new EcampusHttpException("ECAMPUS_LEARNING_PROGRESS_SESSKEY_MISSING");
        }
        return matcher.group(1);
    }

    private URI koreanDashboardUrl() {
        URI dashboardUrl = properties.dashboardUrl();
        String separator = dashboardUrl.getRawQuery() == null ? "?" : "&";
        return URI.create(dashboardUrl + separator + "lang=ko");
    }

    private String bounded(String body) {
        if (body.getBytes(StandardCharsets.UTF_8).length > properties.maxHtmlResponseBytes()) {
            throw new EcampusHttpException("ECAMPUS_LEARNING_PROGRESS_RESPONSE_TOO_LARGE");
        }
        return body;
    }

    private static String formField(String name, String value) {
        return encode(name) + "=" + encode(value);
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }

    private record Rates(double myRate, double highRate) {}
}
