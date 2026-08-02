package com.serinder.ecampus;

import java.io.IOException;
import java.net.CookieManager;
import java.net.CookiePolicy;
import java.net.HttpCookie;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Objects;

public final class EcampusHttpSession implements AutoCloseable {
    private final CookieManager cookieManager;
    private final HttpClient httpClient;
    private final HttpClient noRedirectHttpClient;
    private boolean closed;

    private EcampusHttpSession(Duration connectTimeout) {
        cookieManager = new CookieManager(null, CookiePolicy.ACCEPT_ALL);
        httpClient = HttpClient.newBuilder()
                .cookieHandler(cookieManager)
                .connectTimeout(connectTimeout)
                .followRedirects(HttpClient.Redirect.NORMAL)
                .build();
        noRedirectHttpClient = HttpClient.newBuilder()
                .cookieHandler(cookieManager)
                .connectTimeout(connectTimeout)
                .followRedirects(HttpClient.Redirect.NEVER)
                .build();
    }

    public static EcampusHttpSession create(Duration connectTimeout) {
        Objects.requireNonNull(connectTimeout, "connectTimeout");
        return new EcampusHttpSession(connectTimeout);
    }

    public <T> HttpResponse<T> send(
            HttpRequest request, HttpResponse.BodyHandler<T> bodyHandler) {
        return send(httpClient, request, bodyHandler);
    }

    public <T> HttpResponse<T> sendWithoutRedirect(
            HttpRequest request, HttpResponse.BodyHandler<T> bodyHandler) {
        return send(noRedirectHttpClient, request, bodyHandler);
    }

    private <T> HttpResponse<T> send(
            HttpClient client,
            HttpRequest request,
            HttpResponse.BodyHandler<T> bodyHandler) {
        ensureOpen();
        try {
            return client.send(request, bodyHandler);
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new EcampusHttpException("ECAMPUS_HTTP_INTERRUPTED", exception);
        } catch (IOException exception) {
            throw new EcampusHttpException("ECAMPUS_HTTP_FAILED", exception);
        }
    }

    public <T> HttpResponse<T> requireSuccess(
            HttpRequest request,
            HttpResponse.BodyHandler<T> bodyHandler,
            String errorCode) {
        HttpResponse<T> response = send(request, bodyHandler);
        if (response.statusCode() < 200 || response.statusCode() >= 300) {
            closeBody(response.body());
            throw new EcampusHttpException(errorCode);
        }
        return response;
    }

    public boolean hasCookie(String name) {
        if (closed) {
            return false;
        }
        return cookieManager.getCookieStore().getCookies().stream()
                .map(HttpCookie::getName)
                .anyMatch(name::equals);
    }

    @Override
    public void close() {
        cookieManager.getCookieStore().removeAll();
        closed = true;
    }

    private void ensureOpen() {
        if (closed) {
            throw new EcampusHttpException("ECAMPUS_SESSION_CLOSED");
        }
    }

    private static void closeBody(Object body) {
        if (body instanceof AutoCloseable closeable) {
            try {
                closeable.close();
            } catch (Exception ignored) {
                // The response is already being rejected. Do not expose body details.
            }
        }
    }
}
