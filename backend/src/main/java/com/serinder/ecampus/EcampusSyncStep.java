package com.serinder.ecampus;

public enum EcampusSyncStep {
    AUTHENTICATING(0),
    FETCHING_CALENDAR(1),
    DISCOVERING_COURSES(2),
    IMPORTING_SCHEDULES(3),
    COLLECTING_NOTICES(1),
    INDEXING_NOTICES(2);

    private final int completedSteps;

    EcampusSyncStep(int completedSteps) {
        this.completedSteps = completedSteps;
    }

    public int completedSteps() {
        return completedSteps;
    }
}
