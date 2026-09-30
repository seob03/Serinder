package com.serinder.ecampus;

public enum EcampusSyncJobType {
    SCHEDULES(4, EcampusSyncStep.AUTHENTICATING),
    NOTICES(3, EcampusSyncStep.AUTHENTICATING);

    private final int totalSteps;
    private final EcampusSyncStep initialStep;

    EcampusSyncJobType(int totalSteps, EcampusSyncStep initialStep) {
        this.totalSteps = totalSteps;
        this.initialStep = initialStep;
    }

    public int totalSteps() {
        return totalSteps;
    }

    public EcampusSyncStep initialStep() {
        return initialStep;
    }
}
