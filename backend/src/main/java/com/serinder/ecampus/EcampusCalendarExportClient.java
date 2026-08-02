package com.serinder.ecampus;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Collectors;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.springframework.stereotype.Component;

@Component
public class EcampusCalendarExportClient {
    private static final int MAX_BYTES = 5 * 1024 * 1024;
    private static final int MAX_REDIRECTS = 5;
    private static final String PAGE_INVALID = "ECAMPUS_EXPORT_PAGE_INVALID";
    private static final String RESPONSE_INVALID = "ECAMPUS_EXPORT_RESPONSE_INVALID";
    private static final String URL_INVALID = "ECAMPUS_EXPORT_URL_INVALID";
    private static final String TOO_LARGE = "ECAMPUS_EXPORT_TOO_LARGE";
    private static final String EXPORT_FAILED = "ECAMPUS_EXPORT_FAILED";

    private final EcampusProperties properties;

    public EcampusCalendarExportClient(EcampusProperties properties) {
        this.properties = properties;
    }

    public EcampusCalendarExport download(EcampusHttpSession session) {
        HttpRequest pageRequest = HttpRequest.newBuilder(properties.exportUrl())
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .GET()
                .build();
        HttpResponse<InputStream> pageResponse =
                send(session, pageRequest, PAGE_INVALID);
        byte[] pageBytes = readBounded(pageResponse, PAGE_INVALID);

        Document page = Jsoup.parse(
                new String(pageBytes, StandardCharsets.UTF_8),
                pageResponse.uri().toString());
        Element form = page.selectFirst(
                "form:has(input[name=sesskey]):has(input[name=_qf__core_calendar_export_form])");
        if (form == null || !"post".equalsIgnoreCase(form.attr("method"))) {
            throw new EcampusCalendarExportException(PAGE_INVALID);
        }

        URI submitUri = sameOriginAction(form, pageResponse.uri());
        Map<String, String> fields = new LinkedHashMap<>();
        fields.put("sesskey", requiredValue(form, "input[name=sesskey]"));
        fields.put(
                "_qf__core_calendar_export_form",
                requiredValue(form, "input[name=_qf__core_calendar_export_form]"));
        fields.put("events[exportevents]", "all");
        fields.put("period[timeperiod]", "custom");
        fields.put("export", requiredValue(form, "[name=export]"));

        String exportForm = form(fields);
        HttpRequest exportRequest = HttpRequest.newBuilder(submitUri)
                .timeout(properties.requestTimeout())
                .header("Accept", "text/calendar,*/*")
                .header(
                        "Content-Type",
                        "application/x-www-form-urlencoded; charset=UTF-8")
                .header("Referer", pageResponse.uri().toString())
                .POST(HttpRequest.BodyPublishers.ofString(exportForm))
                .build();
        HttpResponse<InputStream> exportResponse =
                sendExportFollowingSafeRedirects(session, exportRequest);
        URI subscriptionUrl = exportResponse.uri();
        if (!isValidSubscriptionUrl(subscriptionUrl)) {
            closeQuietly(exportResponse.body());
            throw new EcampusCalendarExportException(URL_INVALID);
        }
        byte[] calendar = readBounded(exportResponse, RESPONSE_INVALID);
        if (!isCalendar(calendar)) {
            throw new EcampusCalendarExportException(RESPONSE_INVALID);
        }
        return new EcampusCalendarExport(calendar, subscriptionUrl);
    }

    private HttpResponse<InputStream> send(
            EcampusHttpSession session, HttpRequest request, String errorCode) {
        try {
            return session.requireSuccess(
                    request, HttpResponse.BodyHandlers.ofInputStream(), errorCode);
        } catch (EcampusHttpException exception) {
            throw new EcampusCalendarExportException(errorCode);
        }
    }

    private HttpResponse<InputStream> sendExportFollowingSafeRedirects(
            EcampusHttpSession session, HttpRequest initialRequest) {
        HttpRequest request = initialRequest;
        int redirects = 0;

        while (true) {
            HttpResponse<InputStream> response;
            try {
                response = session.sendWithoutRedirect(
                        request, HttpResponse.BodyHandlers.ofInputStream());
            } catch (EcampusHttpException exception) {
                throw new EcampusCalendarExportException(EXPORT_FAILED);
            }

            int status = response.statusCode();
            if (status >= 200 && status < 300) {
                return response;
            }
            if (!isRedirect(status)) {
                closeQuietly(response.body());
                throw new EcampusCalendarExportException(EXPORT_FAILED);
            }
            if (redirects >= MAX_REDIRECTS) {
                closeQuietly(response.body());
                throw new EcampusCalendarExportException(URL_INVALID);
            }

            URI target = redirectTarget(response, request.uri());
            if (!isSafeRedirectTarget(target)) {
                closeQuietly(response.body());
                throw new EcampusCalendarExportException(URL_INVALID);
            }

            closeQuietly(response.body());
            request = redirectedRequest(request, target, status);
            redirects++;
        }
    }

    private URI redirectTarget(HttpResponse<?> response, URI requestUri) {
        String location = response.headers().firstValue("Location").orElse(null);
        if (location == null || location.isBlank()) {
            return null;
        }
        try {
            return requestUri.resolve(location);
        } catch (IllegalArgumentException exception) {
            return null;
        }
    }

    private boolean isSafeRedirectTarget(URI target) {
        return target != null
                && isHttp(target)
                && sameOrigin(properties.exportUrl(), target)
                && target.getRawUserInfo() == null
                && target.getRawFragment() == null;
    }

    private HttpRequest redirectedRequest(
            HttpRequest previous, URI target, int status) {
        HttpRequest.Builder builder = HttpRequest.newBuilder(target)
                .timeout(properties.requestTimeout())
                .header("Accept", "text/calendar,*/*");
        previous.headers().firstValue("Referer").ifPresent(value ->
                builder.header("Referer", value));

        if (status == 307 || status == 308) {
            previous.headers().firstValue("Content-Type").ifPresent(value ->
                    builder.header("Content-Type", value));
            return builder.method(
                            previous.method(),
                            previous.bodyPublisher()
                                    .orElse(HttpRequest.BodyPublishers.noBody()))
                    .build();
        }
        return builder.GET().build();
    }

    private static boolean isRedirect(int status) {
        return status == 301
                || status == 302
                || status == 303
                || status == 307
                || status == 308;
    }

    private byte[] readBounded(
            HttpResponse<InputStream> response, String invalidResponseCode) {
        long contentLength = response.headers()
                .firstValueAsLong("Content-Length")
                .orElse(-1);
        if (contentLength > MAX_BYTES) {
            closeQuietly(response.body());
            throw new EcampusCalendarExportException(TOO_LARGE);
        }

        try (InputStream input = response.body();
                ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int total = 0;
            int read;
            while ((read = input.read(buffer)) != -1) {
                total += read;
                if (total > MAX_BYTES) {
                    throw new EcampusCalendarExportException(TOO_LARGE);
                }
                output.write(buffer, 0, read);
            }
            return output.toByteArray();
        } catch (EcampusCalendarExportException exception) {
            throw exception;
        } catch (IOException exception) {
            throw new EcampusCalendarExportException(invalidResponseCode);
        }
    }

    private URI sameOriginAction(Element form, URI pageUri) {
        String action = form.attr("action");
        if (action.isBlank()) {
            throw new EcampusCalendarExportException(PAGE_INVALID);
        }

        URI resolved;
        try {
            resolved = pageUri.resolve(action);
        } catch (IllegalArgumentException exception) {
            throw new EcampusCalendarExportException(PAGE_INVALID);
        }
        if (!isHttp(resolved) || !sameOrigin(properties.exportUrl(), resolved)) {
            throw new EcampusCalendarExportException(PAGE_INVALID);
        }
        return resolved;
    }

    private static boolean sameOrigin(URI expected, URI actual) {
        return expected.getScheme().equalsIgnoreCase(actual.getScheme())
                && Objects.equals(
                        lower(expected.getHost()), lower(actual.getHost()))
                && effectivePort(expected) == effectivePort(actual);
    }

    private static boolean isHttp(URI uri) {
        return "http".equalsIgnoreCase(uri.getScheme())
                || "https".equalsIgnoreCase(uri.getScheme());
    }

    private boolean isValidSubscriptionUrl(URI uri) {
        if (!isHttp(uri)
                || !sameOrigin(properties.exportUrl(), uri)
                || !"/calendar/export_execute.php".equals(uri.getRawPath())
                || uri.getRawUserInfo() != null
                || uri.getRawFragment() != null) {
            return false;
        }

        Map<String, List<String>> parameters = queryParameters(uri.getRawQuery());
        return hasSingleNonBlankValue(parameters, "userid")
                && hasSingleNonBlankValue(parameters, "authtoken")
                && hasSingleExactValue(parameters, "preset_what", "all")
                && hasSingleExactValue(parameters, "preset_time", "custom");
    }

    private static Map<String, List<String>> queryParameters(String rawQuery) {
        if (rawQuery == null || rawQuery.isEmpty()) {
            return Map.of();
        }

        Map<String, List<String>> parameters = new LinkedHashMap<>();
        try {
            for (String pair : rawQuery.split("&", -1)) {
                int separator = pair.indexOf('=');
                String name = decodeQueryComponent(
                        separator < 0 ? pair : pair.substring(0, separator));
                String value = decodeQueryComponent(
                        separator < 0 ? "" : pair.substring(separator + 1));
                parameters.computeIfAbsent(name, ignored -> new ArrayList<>()).add(value);
            }
            return parameters;
        } catch (IllegalArgumentException exception) {
            return Map.of();
        }
    }

    private static String decodeQueryComponent(String value) {
        return java.net.URLDecoder.decode(value, StandardCharsets.UTF_8);
    }

    private static boolean hasSingleNonBlankValue(
            Map<String, List<String>> parameters, String name) {
        List<String> values = parameters.get(name);
        return values != null && values.size() == 1 && !values.get(0).isBlank();
    }

    private static boolean hasSingleExactValue(
            Map<String, List<String>> parameters, String name, String expectedValue) {
        List<String> values = parameters.get(name);
        return values != null && values.size() == 1 && expectedValue.equals(values.get(0));
    }

    private static int effectivePort(URI uri) {
        if (uri.getPort() >= 0) {
            return uri.getPort();
        }
        return "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    private static String lower(String value) {
        return value == null ? null : value.toLowerCase(Locale.ROOT);
    }

    private static String requiredValue(Element form, String selector) {
        Element field = form.selectFirst(selector);
        if (field == null || field.val().isBlank()) {
            throw new EcampusCalendarExportException(PAGE_INVALID);
        }
        return field.val();
    }

    private static String form(Map<String, String> fields) {
        return fields.entrySet().stream()
                .map(entry -> encode(entry.getKey()) + "=" + encode(entry.getValue()))
                .collect(Collectors.joining("&"));
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }

    private static boolean isCalendar(byte[] content) {
        String text = new String(content, StandardCharsets.UTF_8);
        if (!text.isEmpty() && text.charAt(0) == '\uFEFF') {
            text = text.substring(1);
        }
        return text.stripLeading().startsWith("BEGIN:VCALENDAR");
    }

    private static void closeQuietly(InputStream input) {
        try {
            input.close();
        } catch (IOException ignored) {
            // The response is being rejected; keep the error sanitized.
        }
    }
}
