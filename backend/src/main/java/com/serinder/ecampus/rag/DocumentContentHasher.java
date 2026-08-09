package com.serinder.ecampus.rag;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import org.springframework.stereotype.Component;

@Component
public final class DocumentContentHasher {
    private static final String INDEX_FORMAT_VERSION = "metadata-v3";

    public String hash(CollectedDocument document) {
        String canonical = String.join("\u001f",
                INDEX_FORMAT_VERSION,
                document.sourceType().name(),
                normalize(document.externalCourseId()),
                normalize(document.courseName()),
                normalize(document.title()),
                normalize(document.body()),
                normalize(document.bodyHtml()),
                normalize(document.author()),
                document.publishedAt() == null ? "" : document.publishedAt().toString(),
                normalize(document.sourceUrl().toString()));
        return hex(sha256(canonical));
    }

    private String normalize(String value) {
        if (value == null) {
            return "";
        }
        String lineNormalized = value.replace("\r\n", "\n").replace('\r', '\n');
        String[] lines = lineNormalized.split("\n", -1);
        for (int index = 0; index < lines.length; index++) {
            lines[index] = lines[index].stripTrailing();
        }
        return String.join("\n", lines).stripTrailing();
    }

    private byte[] sha256(String value) {
        try {
            return MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException("SHA-256 is not available", exception);
        }
    }

    private String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) {
            result.append(String.format("%02x", value));
        }
        return result.toString();
    }
}
