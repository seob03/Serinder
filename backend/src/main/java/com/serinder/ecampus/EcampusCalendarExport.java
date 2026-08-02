package com.serinder.ecampus;

import java.net.URI;
import java.util.Objects;

public record EcampusCalendarExport(byte[] content, URI subscriptionUrl) {
    public EcampusCalendarExport {
        content = content.clone();
        Objects.requireNonNull(subscriptionUrl);
    }

    @Override
    public byte[] content() {
        return content.clone();
    }
}
