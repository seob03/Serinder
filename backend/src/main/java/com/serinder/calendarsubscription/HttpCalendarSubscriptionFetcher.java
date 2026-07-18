package com.serinder.calendarsubscription;

import com.serinder.calendarimport.ImportTooLargeException;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import org.springframework.stereotype.Component;

@Component
class HttpCalendarSubscriptionFetcher implements CalendarSubscriptionFetcher {
    private static final int MAX_BYTES = 5 * 1024 * 1024;

    private final CalendarSubscriptionUrlValidator validator;
    private final HttpClient client;

    HttpCalendarSubscriptionFetcher(CalendarSubscriptionUrlValidator validator) {
        this.validator = validator;
        this.client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(10))
                .followRedirects(HttpClient.Redirect.NEVER)
                .build();
    }

    @Override
    public byte[] fetch(URI uri) {
        URI safeUri = validator.validate(uri.toString());
        HttpRequest request = HttpRequest.newBuilder(safeUri)
                .timeout(Duration.ofSeconds(30))
                .header("Accept", "text/calendar, application/octet-stream;q=0.8")
                .GET()
                .build();
        try {
            HttpResponse<InputStream> response = client.send(request, HttpResponse.BodyHandlers.ofInputStream());
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                closeQuietly(response.body());
                throw new CalendarSubscriptionFetchException("FETCH_HTTP_ERROR");
            }
            long contentLength = response.headers().firstValueAsLong("Content-Length").orElse(-1);
            if (contentLength > MAX_BYTES) {
                closeQuietly(response.body());
                throw new ImportTooLargeException();
            }
            try (InputStream body = response.body()) {
                return readBounded(body);
            }
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new CalendarSubscriptionFetchException("FETCH_INTERRUPTED");
        } catch (IOException exception) {
            throw new CalendarSubscriptionFetchException("FETCH_FAILED");
        }
    }

    static byte[] readBounded(InputStream input) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int total = 0;
        int read;
        while ((read = input.read(buffer)) != -1) {
            total += read;
            if (total > MAX_BYTES) {
                throw new ImportTooLargeException();
            }
            output.write(buffer, 0, read);
        }
        return output.toByteArray();
    }

    private void closeQuietly(InputStream input) {
        try {
            input.close();
        } catch (IOException ignored) {
            // The response is already rejected; no URL or response details are logged.
        }
    }
}
