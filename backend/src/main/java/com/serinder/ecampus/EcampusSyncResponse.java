package com.serinder.ecampus;

public record EcampusSyncResponse(
        int scheduleCount, int documentCount, boolean partial) {}
