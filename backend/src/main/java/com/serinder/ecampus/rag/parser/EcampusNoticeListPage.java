package com.serinder.ecampus.rag.parser;

import java.util.List;

public record EcampusNoticeListPage(
        List<EcampusActivityLink> notices,
        int currentPage,
        int totalPages) {

    public EcampusNoticeListPage {
        notices = List.copyOf(notices);
        if (currentPage < 1 || totalPages < currentPage) {
            throw new IllegalArgumentException("invalid notice pagination");
        }
    }
}
