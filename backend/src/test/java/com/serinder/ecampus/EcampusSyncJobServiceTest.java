package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.doAnswer;

import com.serinder.common.ResourceNotFoundException;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayDeque;
import java.util.Queue;
import java.util.UUID;
import java.util.concurrent.Executor;
import java.util.function.Consumer;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class EcampusSyncJobServiceTest {
    @Mock EcampusScheduleConnectionService connections;
    @Mock EcampusNoticeSyncService noticeSync;

    private final Queue<Runnable> tasks = new ArrayDeque<>();
    private EcampusSyncJobService jobs;
    private UUID userId;

    @BeforeEach
    void setUp() {
        Executor controlledExecutor = tasks::add;
        Clock clock = Clock.fixed(Instant.parse("2026-09-30T12:00:00Z"), ZoneOffset.UTC);
        jobs = new EcampusSyncJobService(
                connections, noticeSync, controlledExecutor, clock);
        userId = UUID.randomUUID();
    }

    @Test
    void startsAQueuedJobAndCompletesItWithReportedProgress() {
        Instant refreshedAt = Instant.parse("2026-09-30T11:59:00Z");
        doAnswer(invocation -> {
            @SuppressWarnings("unchecked")
            Consumer<EcampusSyncStep> progress = invocation.getArgument(3);
            progress.accept(EcampusSyncStep.AUTHENTICATING);
            progress.accept(EcampusSyncStep.FETCHING_CALENDAR);
            progress.accept(EcampusSyncStep.DISCOVERING_COURSES);
            progress.accept(EcampusSyncStep.IMPORTING_SCHEDULES);
            return new EcampusScheduleConnectionResponse(24, true, refreshedAt);
        }).when(connections).connect(
                org.mockito.ArgumentMatchers.eq(userId),
                org.mockito.ArgumentMatchers.eq("22010000"),
                org.mockito.ArgumentMatchers.eq("secret-password"),
                org.mockito.ArgumentMatchers.any());

        EcampusSyncJobResponse started =
                jobs.startSchedules(userId, "22010000", "secret-password");

        assertThat(started.type()).isEqualTo(EcampusSyncJobType.SCHEDULES);
        assertThat(started.status()).isEqualTo(EcampusSyncJobStatus.QUEUED);
        assertThat(started.step()).isEqualTo(EcampusSyncStep.AUTHENTICATING);
        assertThat(started.completedSteps()).isZero();
        assertThat(started.totalSteps()).isEqualTo(4);

        tasks.remove().run();

        EcampusSyncJobResponse completed = jobs.get(userId, started.jobId());
        assertThat(completed.status()).isEqualTo(EcampusSyncJobStatus.COMPLETED);
        assertThat(completed.completedSteps()).isEqualTo(4);
        assertThat(completed.scheduleCount()).isEqualTo(24);
        assertThat(completed.autoRefreshEnabled()).isTrue();
        assertThat(completed.lastRefreshedAt()).isEqualTo(refreshedAt);
        assertThat(completed.errorCode()).isNull();
    }

    @Test
    void exposesARecognizedFailureWithoutCredentials() {
        doAnswer(invocation -> {
            @SuppressWarnings("unchecked")
            Consumer<EcampusSyncStep> progress = invocation.getArgument(3);
            progress.accept(EcampusSyncStep.AUTHENTICATING);
            throw new EcampusAuthenticationException("ECAMPUS_INVALID_CREDENTIALS");
        }).when(connections).connect(
                org.mockito.ArgumentMatchers.eq(userId),
                org.mockito.ArgumentMatchers.eq("22010000"),
                org.mockito.ArgumentMatchers.eq("wrong-secret"),
                org.mockito.ArgumentMatchers.any());

        EcampusSyncJobResponse started =
                jobs.startSchedules(userId, "22010000", "wrong-secret");
        tasks.remove().run();

        EcampusSyncJobResponse failed = jobs.get(userId, started.jobId());
        assertThat(failed.status()).isEqualTo(EcampusSyncJobStatus.FAILED);
        assertThat(failed.errorCode()).isEqualTo("ECAMPUS_INVALID_CREDENTIALS");
        assertThat(failed.toString()).doesNotContain("wrong-secret");
    }

    @Test
    void returnsTheActiveJobInsteadOfStartingADuplicate() {
        EcampusSyncJobResponse first =
                jobs.startSchedules(userId, "22010000", "first-password");
        EcampusSyncJobResponse second =
                jobs.startSchedules(userId, "22010000", "second-password");

        assertThat(second.jobId()).isEqualTo(first.jobId());
        assertThat(tasks).hasSize(1);
    }

    @Test
    void hidesJobsOwnedByAnotherUser() {
        EcampusSyncJobResponse started =
                jobs.startSchedules(userId, "22010000", "secret-password");

        assertThatThrownBy(() -> jobs.get(UUID.randomUUID(), started.jobId()))
                .isInstanceOf(ResourceNotFoundException.class);
    }

    @Test
    void completesANoticeJobWithNoticeSpecificSteps() {
        doAnswer(invocation -> {
            @SuppressWarnings("unchecked")
            Consumer<EcampusSyncStep> progress = invocation.getArgument(3);
            progress.accept(EcampusSyncStep.AUTHENTICATING);
            progress.accept(EcampusSyncStep.COLLECTING_NOTICES);
            progress.accept(EcampusSyncStep.INDEXING_NOTICES);
            return new EcampusNoticeSyncResponse(7, true);
        }).when(noticeSync).sync(
                org.mockito.ArgumentMatchers.eq(userId),
                org.mockito.ArgumentMatchers.eq("22010000"),
                org.mockito.ArgumentMatchers.eq("secret-password"),
                org.mockito.ArgumentMatchers.any());

        EcampusSyncJobResponse started =
                jobs.startNotices(userId, "22010000", "secret-password");
        assertThat(started.type()).isEqualTo(EcampusSyncJobType.NOTICES);
        assertThat(started.totalSteps()).isEqualTo(3);

        tasks.remove().run();

        EcampusSyncJobResponse completed = jobs.get(userId, started.jobId());
        assertThat(completed.status()).isEqualTo(EcampusSyncJobStatus.COMPLETED);
        assertThat(completed.completedSteps()).isEqualTo(3);
        assertThat(completed.noticeCount()).isEqualTo(7);
        assertThat(completed.partial()).isTrue();
    }
}
