package com.serinder.ecampus;

import java.net.URLEncoder;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.function.Supplier;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

@Component
public class EcampusAuthenticator {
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
        String body = formField("id", studentId)
                + "&"
                + formField("password", password)
                + "&"
                + formField("rtUrl", properties.portalRedirectUrl());
        HttpRequest request = HttpRequest.newBuilder(properties.portalLoginActionUrl())
                .timeout(properties.requestTimeout())
                .header(
                        "Content-Type",
                        "application/x-www-form-urlencoded; charset=UTF-8")
                .header("Referer", properties.portalReferer().toString())
                .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8))
                .build();

        HttpResponse<Void> response;
        try {
            response = session.send(request, HttpResponse.BodyHandlers.discarding());
        } catch (EcampusHttpException exception) {
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }

        if (response.statusCode() == 401 || response.statusCode() == 403) {
            throw new EcampusAuthenticationException(INVALID_CREDENTIALS);
        }
        if (response.statusCode() < 200 || response.statusCode() >= 300) {
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }
        if (!session.hasCookie("PO1_JSESSIONID") || !session.hasCookie("ssotoken")) {
            throw new EcampusAuthenticationException(PORTAL_LOGIN_FAILED);
        }
    }

    private void loginEcampus(EcampusHttpSession session) {
        HttpRequest request = HttpRequest.newBuilder(properties.ssoUrl())
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .GET()
                .build();

        try {
            session.requireSuccess(
                    request, HttpResponse.BodyHandlers.discarding(), SSO_FAILED);
        } catch (EcampusHttpException exception) {
            throw new EcampusAuthenticationException(SSO_FAILED);
        }
        if (!session.hasCookie("MoodleSession")) {
            throw new EcampusAuthenticationException(SSO_FAILED);
        }
    }

    private static String formField(String name, String value) {
        return encode(name) + "=" + encode(value == null ? "" : value);
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }
}
