package com.serinder.ecampus.rag.parser;

import java.net.URI;

public record EcampusCourseLink(
        String externalCourseId,
        String courseName,
        URI sourceUrl) {}
