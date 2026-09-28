package com.serinder.ecampus.progress;

import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class EcampusLearningProgressService {
    private final EcampusLearningProgressSnapshotRepository snapshots;
    private final EcampusLearningProgressSyncRepository syncs;

    EcampusLearningProgressService(
            EcampusLearningProgressSnapshotRepository snapshots,
            EcampusLearningProgressSyncRepository syncs) {
        this.snapshots = snapshots;
        this.syncs = syncs;
    }

    @Transactional
    public void replace(UUID userId, List<EcampusLearningProgress> progress) {
        Instant now = Instant.now();
        snapshots.deleteAllByUserId(userId);
        snapshots.saveAll(progress.stream()
                .map(item -> new EcampusLearningProgressSnapshot(
                        UUID.randomUUID(),
                        userId,
                        item.externalCourseId(),
                        item.courseName(),
                        item.myRate(),
                        item.highRate(),
                        now))
                .toList());
        syncs.save(new EcampusLearningProgressSync(userId, now));
    }

    @Transactional(readOnly = true)
    public EcampusLearningProgressListResponse list(UUID userId) {
        return syncs.findById(userId)
                .map(sync -> new EcampusLearningProgressListResponse(
                        true,
                        snapshots.findAllByUserIdOrderByCourseNameAsc(userId).stream()
                                .map(this::response)
                                .toList(),
                        sync.getLastSyncedAt()))
                .orElseGet(() -> new EcampusLearningProgressListResponse(
                        false, List.of(), null));
    }

    private EcampusLearningProgressResponse response(EcampusLearningProgressSnapshot snapshot) {
        return new EcampusLearningProgressResponse(
                snapshot.getExternalCourseId(),
                snapshot.getCourseName(),
                snapshot.getMyRate(),
                snapshot.getHighRate(),
                achievementRate(snapshot.getMyRate(), snapshot.getHighRate()));
    }

    private static double achievementRate(double myRate, double highRate) {
        if (highRate == 0) {
            return myRate == 0 ? 0 : 100;
        }
        return Math.round(Math.min(100, myRate / highRate * 100) * 10) / 10.0;
    }
}
