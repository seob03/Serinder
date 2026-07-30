package com.serinder.ecampus;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Supplier;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

@Component
public class EcampusAuthenticator {
    private static final Logger log = LoggerFactory.getLogger(EcampusAuthenticator.class);
    private static final String INVALID_CREDENTIALS = "ECAMPUS_INVALID_CREDENTIALS";
    private static final String PORTAL_LOGIN_FAILED = "ECAMPUS_PORTAL_LOGIN_FAILED";
    private static final String SSO_FAILED = "ECAMPUS_SSO_FAILED";

    private final EcampusProperties properties;
    private final Supplier<EcampusHttpSession> sessionFactory;

    @Autowired
    public EcampusAuthenticator(EcampusProperties properties) {
        this(properties, () -> EcampusHttpSession.create(properties.connectTimeout()));
    }

    EcampusAuthenticator(
            EcampusProperties properties, Supplier<EcampusHttpSession> sessionFactory) {
        this.properties = properties;
        this.sessionFactory = sessionFactory;
    }

    public EcampusHttpSession authenticate(String studentId, String password) {
        EcampusHttpSession session = sessionFactory.get();
        try {
            loginPortal(session, studentId, password);
            loginEcampus(session);
            return session;
        } catch (RuntimeException exception) {
            session.close();
            throw exception;
        }
    }

    private void loginPortal(
            EcampusHttpSession session, String studentId, String password) {
        PortalLoginForm loginForm = loadPortalLoginForm(session);
        Map<String, String> fields = new LinkedHashMap<>(loginForm.fields());
        fields.put("id", studentId);
        fields.put("password", password);
        fields.put("rtUrl", properties.portalRedirectUrl());

        HttpRequest request = HttpRequest.newBuilder(loginForm.action())
                .timeout(properties.requestTimeout())
                .header(
                        "Content-Type",
                        "application/x-www-form-urlencoded; charset=UTF-8")
                .header("Referer", properties.portalReferer().toString())
                .POST(HttpRequest.BodyPublishers.ofString(
                        form(fields), StandardCharsets.UTF_8))
                .build();

        HttpResponse<Void> response;
        try {
            response = session.send(request, HttpResponse.BodyHandlers.discarding());
        } catch (EcampusHttpException exception) {
            log.warn(
                    "ecampus-auth stage=portal-login-submit result=failed reason=http-error failureType={}",
                    rootCauseType(exception));
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }

        logResponse("portal-login-submit", response);
        if (response.statusCode() == 401 || response.statusCode() == 403) {
            log.warn(
                    "ecampus-auth stage=portal-login-submit result=failed reason=credentials-rejected status={}",
                    response.statusCode());
            throw new EcampusAuthenticationException(INVALID_CREDENTIALS);
        }
        if (response.statusCode() < 200 || response.statusCode() >= 300) {
            log.warn(
                    "ecampus-auth stage=portal-login-submit result=failed reason=unexpected-status status={}",
                    response.statusCode());
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }
        boolean portalSession = session.hasCookie("PO1_JSESSIONID");
        boolean ssoToken = session.hasCookie("ssotoken");
        log.info(
                "ecampus-auth stage=portal-cookie-check PO1_JSESSIONID={} ssotoken={}",
                portalSession,
                ssoToken);
        if (!portalSession || !ssoToken) {
            log.warn(
                    "ecampus-auth stage=portal-cookie-check result=failed reason=required-cookie-missing PO1_JSESSIONID={} ssotoken={}",
                    portalSession,
                    ssoToken);
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }
    }

    private PortalLoginForm loadPortalLoginForm(EcampusHttpSession session) {
        HttpRequest request = HttpRequest.newBuilder(properties.portalLoginPageUrl())
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .GET()
                .build();

        HttpResponse<String> response;
        try {
            response = session.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        } catch (EcampusHttpException exception) {
            log.warn(
                    "ecampus-auth stage=portal-login-page result=failed reason=http-error failureType={}",
                    rootCauseType(exception));
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }
        logResponse("portal-login-page", response);
        if (response.statusCode() < 200 || response.statusCode() >= 300) {
            log.warn(
                    "ecampus-auth stage=portal-login-page result=failed reason=unexpected-status status={}",
                    response.statusCode());
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }

        Document document = Jsoup.parse(
                response.body(), properties.portalLoginPageUrl().toString());
        Element form = document.selectFirst(
                "form:has(input[name=id]):has(input[name=password])");
        if (form == null) {
            log.warn("ecampus-auth stage=portal-form-parse result=failed reason=form-not-found");
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }

        URI action = properties.portalLoginPageUrl().resolve(form.attr("action"));
        if (!sameOrigin(properties.portalLoginPageUrl(), action)) {
            log.warn(
                    "ecampus-auth stage=portal-form-parse result=failed reason=cross-origin-action actionPath={}",
                    safePath(action));
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }

        Map<String, String> fields = new LinkedHashMap<>();
        for (Element input : form.select("input[name]")) {
            fields.put(input.attr("name"), input.attr("value"));
        }
        log.info(
                "ecampus-auth stage=portal-form-parse result=success actionPath={} fieldNames={}",
                safePath(action),
                fields.keySet());
        return new PortalLoginForm(action, fields);
    }

    private void loginEcampus(EcampusHttpSession session) {
        HttpRequest request = HttpRequest.newBuilder(properties.ssoUrl())
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .GET()
                .build();

        try {
            HttpResponse<Void> response = session.requireSuccess(
                    request, HttpResponse.BodyHandlers.discarding(), SSO_FAILED);
            logResponse("ecampus-sso", response);
        } catch (EcampusHttpException exception) {
            log.warn(
                    "ecampus-auth stage=ecampus-sso result=failed reason=http-error failureType={}",
                    rootCauseType(exception));
            throw new EcampusAuthenticationException(SSO_FAILED);
        }
        boolean moodleSession = session.hasCookie("MoodleSession");
        log.info(
                "ecampus-auth stage=ecampus-cookie-check MoodleSession={}",
                moodleSession);
        if (!moodleSession) {
            log.warn(
                    "ecampus-auth stage=ecampus-cookie-check result=failed reason=required-cookie-missing MoodleSession=false");
            throw new EcampusAuthenticationException(SSO_FAILED);
        }
    }

    private static String formField(String name, String value) {
        return encode(name) + "=" + encode(value == null ? "" : value);
    }

    private static String form(Map<String, String> fields) {
        return fields.entrySet().stream()
                .map(entry -> formField(entry.getKey(), entry.getValue()))
                .reduce((left, right) -> left + "&" + right)
                .orElse("");
    }

    private static boolean sameOrigin(URI expected, URI actual) {
        return expected.getScheme().equalsIgnoreCase(actual.getScheme())
                && expected.getHost().equalsIgnoreCase(actual.getHost())
                && effectivePort(expected) == effectivePort(actual);
    }

    private static int effectivePort(URI uri) {
        if (uri.getPort() >= 0) {
            return uri.getPort();
        }
        return "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }

    private static void logResponse(String stage, HttpResponse<?> response) {
        log.info(
                "ecampus-auth stage={} result=response status={} finalPath={} redirects={}",
                stage,
                response.statusCode(),
                safePath(response.uri()),
                redirectStatuses(response));
    }

    private static List<Integer> redirectStatuses(HttpResponse<?> response) {
        java.util.ArrayList<Integer> statuses = new java.util.ArrayList<>();
        HttpResponse<?> current = response;
        while (current.previousResponse().isPresent()) {
            current = current.previousResponse().orElseThrow();
            statuses.add(0, current.statusCode());
        }
        return List.copyOf(statuses);
    }

    private static String safePath(URI uri) {
        String path = uri.getPath();
        return path == null || path.isBlank() ? "/" : path;
    }

    private static String rootCauseType(Throwable throwable) {
        Throwable current = throwable;
        while (current.getCause() != null && current.getCause() != current) {
            current = current.getCause();
        }
        return current.getClass().getSimpleName();
    }

    private record PortalLoginForm(URI action, Map<String, String> fields) {}
}
