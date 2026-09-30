package com.serinder.ecampus;

import com.serinder.calendarsubscription.CalendarSubscriptionRefreshException;
import com.serinder.common.ResourceNotFoundException;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;

@Service
public class EcampusSyncJobService {
    private static final Duration RETENTION = Duration.ofMinutes(10);

    private final EcampusScheduleConnectionService scheduleConnections;
    private final EcampusNoticeSyncService noticeSync;
    private final Executor executor;
    private final Clock clock;
    private final Map<UUID, Job> jobs = new ConcurrentHashMap<>();
    private final Map<JobKey, UUID> activeJobs = new ConcurrentHashMap<>();

    @Autowired
    public EcampusSyncJobService(
            EcampusScheduleConnectionService scheduleConnections,
            EcampusNoticeSyncService noticeSync,
            @Qualifier("ecampusSyncExecutor") Executor executor) {
        this(scheduleConnections, noticeSync, executor, Clock.systemUTC());
    }

    EcampusSyncJobService(
            EcampusScheduleConnectionService scheduleConnections,
            EcampusNoticeSyncService noticeSync,
            Executor executor,
            Clock clock) {
        this.scheduleConnections = scheduleConnections;
        this.noticeSync = noticeSync;
        this.executor = executor;
        this.clock = clock;
    }

    public EcampusSyncJobResponse startSchedules(
            UUID userId, String studentId, String password) {
        return start(EcampusSyncJobType.SCHEDULES, userId, studentId, password);
    }

    public EcampusSyncJobResponse startNotices(
            UUID userId, String studentId, String password) {
        return start(EcampusSyncJobType.NOTICES, userId, studentId, password);
    }

    public EcampusSyncJobResponse get(UUID userId, UUID jobId) {
        removeExpiredJobs();
        Job job = jobs.get(jobId);
        if (job == null || !job.userId.equals(userId)) throw new ResourceNotFoundException();
        return job.snapshot(clock.instant());
    }

    private synchronized EcampusSyncJobResponse start(
            EcampusSyncJobType type, UUID userId, String studentId, String password) {
        removeExpiredJobs();
        JobKey key = new JobKey(userId, type);
        UUID activeId = activeJobs.get(key);
        Job active = activeId == null ? null : jobs.get(activeId);
        if (active != null && active.isActive()) return active.snapshot(clock.instant());

        Job job = new Job(UUID.randomUUID(), userId, type, clock.instant());
        jobs.put(job.id, job);
        activeJobs.put(key, job.id);
        executor.execute(() -> run(job, key, studentId, password));
        return job.snapshot(clock.instant());
    }

    private void run(Job job, JobKey key, String studentId, String password) {
        job.start();
        try {
            if (job.type == EcampusSyncJobType.SCHEDULES) {
                EcampusScheduleConnectionResponse result = scheduleConnections.connect(
                        job.userId, studentId, password, job::advance);
                job.completeSchedules(result, clock.instant());
            } else {
                EcampusNoticeSyncResponse result = noticeSync.sync(
                        job.userId, studentId, password, job::advance);
                job.completeNotices(result, clock.instant());
            }
        } catch (RuntimeException exception) {
            job.fail(errorCode(exception), clock.instant());
        } finally {
            activeJobs.remove(key, job.id);
        }
    }

    private void removeExpiredJobs() {
        Instant cutoff = clock.instant().minus(RETENTION);
        jobs.entrySet().removeIf(entry -> entry.getValue().finishedBefore(cutoff));
    }

    private static String errorCode(RuntimeException exception) {
        if (exception instanceof EcampusAuthenticationException authentication) {
            return authentication.getCode();
        }
        if (exception instanceof EcampusCalendarExportException export) {
            return export.getCode();
        }
        if (exception instanceof EcampusHttpException
                || exception instanceof CalendarSubscriptionRefreshException) {
            return exception.getMessage();
        }
        return "ECAMPUS_SYNC_FAILED";
    }

    private record JobKey(UUID userId, EcampusSyncJobType type) {}

    private static final class Job {
        private final UUID id;
        private final UUID userId;
        private final EcampusSyncJobType type;
        private final Instant startedAt;
        private EcampusSyncJobStatus status = EcampusSyncJobStatus.QUEUED;
        private EcampusSyncStep step;
        private int completedSteps;
        private Instant finishedAt;
        private Integer scheduleCount;
        private Boolean autoRefreshEnabled;
        private Instant lastRefreshedAt;
        private Integer noticeCount;
        private Boolean partial;
        private String errorCode;

        private Job(UUID id, UUID userId, EcampusSyncJobType type, Instant startedAt) {
            this.id = id;
            this.userId = userId;
            this.type = type;
            this.startedAt = startedAt;
            this.step = type.initialStep();
        }

        synchronized void start() {
            status = EcampusSyncJobStatus.RUNNING;
        }

        synchronized void advance(EcampusSyncStep nextStep) {
            status = EcampusSyncJobStatus.RUNNING;
            step = nextStep;
            completedSteps = nextStep.completedSteps();
        }

        synchronized void completeSchedules(
                EcampusScheduleConnectionResponse result, Instant completedAt) {
            scheduleCount = result.scheduleCount();
            autoRefreshEnabled = result.autoRefreshEnabled();
            lastRefreshedAt = result.lastRefreshedAt();
            complete(completedAt);
        }

        synchronized void completeNotices(EcampusNoticeSyncResponse result, Instant completedAt) {
            noticeCount = result.noticeCount();
            partial = result.partial();
            complete(completedAt);
        }

        private void complete(Instant completedAt) {
            status = EcampusSyncJobStatus.COMPLETED;
            completedSteps = type.totalSteps();
            finishedAt = completedAt;
        }

        synchronized void fail(String code, Instant failedAt) {
            status = EcampusSyncJobStatus.FAILED;
            errorCode = code;
            finishedAt = failedAt;
        }

        synchronized boolean isActive() {
            return status == EcampusSyncJobStatus.QUEUED
                    || status == EcampusSyncJobStatus.RUNNING;
        }

        synchronized boolean finishedBefore(Instant cutoff) {
            return finishedAt != null && finishedAt.isBefore(cutoff);
        }

        synchronized EcampusSyncJobResponse snapshot(Instant now) {
            Instant end = finishedAt == null ? now : finishedAt;
            return new EcampusSyncJobResponse(
                    id,
                    type,
                    status,
                    step,
                    completedSteps,
                    type.totalSteps(),
                    Math.max(0, Duration.between(startedAt, end).toSeconds()),
                    scheduleCount,
                    autoRefreshEnabled,
                    lastRefreshedAt,
                    noticeCount,
                    partial,
                    errorCode);
        }
    }
}
