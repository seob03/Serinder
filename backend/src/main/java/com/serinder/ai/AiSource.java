package com.serinder.ai;

import java.net.URI;
import java.util.Objects;

public record AiSource(String courseName, String title, URI url) {
    public AiSource {
        title = Objects.requireNonNull(title, "title");
        url = Objects.requireNonNull(url, "url");
    }
}
