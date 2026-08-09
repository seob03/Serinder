package com.serinder.ecampus;

import java.time.Instant;
import java.util.List;

public record EcampusNoticeListResponse(
        List<EcampusNoticeResponse> notices,
        Instant lastSyncedAt) {

    public EcampusNoticeListResponse {
        notices = List.copyOf(notices);
    }
}
