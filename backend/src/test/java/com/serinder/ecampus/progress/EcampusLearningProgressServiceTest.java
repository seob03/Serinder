package com.serinder.ecampus.progress;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class EcampusLearningProgressServiceTest {
    @Mock EcampusLearningProgressSnapshotRepository snapshots;
    @Mock EcampusLearningProgressSyncRepository syncs;

    private EcampusLearningProgressService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        service = new EcampusLearningProgressService(snapshots, syncs);
        userId = UUID.randomUUID();
    }

    @Test
    void replacesTheUsersSnapshotAndMarksItAvailableEvenWhenNoCoursesExist() {
        service.replace(userId, List.of());

        verify(snapshots).deleteAllByUserId(userId);
        verify(snapshots).saveAll(List.of());
        ArgumentCaptor<EcampusLearningProgressSync> marker =
                ArgumentCaptor.forClass(EcampusLearningProgressSync.class);
        verify(syncs).save(marker.capture());
        assertThat(marker.getValue().getUserId()).isEqualTo(userId);
        assertThat(marker.getValue().getLastSyncedAt()).isNotNull();
    }

    @Test
    void listsRatesRelativeToTheHighLearningBenchmark() {
        Instant syncedAt = Instant.parse("2026-09-28T03:00:00Z");
        when(syncs.findById(userId))
                .thenReturn(Optional.of(new EcampusLearningProgressSync(userId, syncedAt)));
        when(snapshots.findAllByUserIdOrderByCourseNameAsc(userId)).thenReturn(List.of(
                new EcampusLearningProgressSnapshot(
                        UUID.randomUUID(), userId, "10", "동양고전강독2", 28.6, 28.6, syncedAt),
                new EcampusLearningProgressSnapshot(
                        UUID.randomUUID(), userId, "20", "현대예술의이해", 14.3, 28.6, syncedAt)));

        EcampusLearningProgressListResponse response = service.list(userId);

        assertThat(response.available()).isTrue();
        assertThat(response.lastSyncedAt()).isEqualTo(syncedAt);
        assertThat(response.courses()).extracting(EcampusLearningProgressResponse::achievementRate)
                .containsExactly(100.0, 50.0);
    }

    @Test
    void returnsLockedStateBeforeAProgressSnapshotHasBeenCollected() {
        when(syncs.findById(userId)).thenReturn(Optional.empty());

        EcampusLearningProgressListResponse response = service.list(userId);

        assertThat(response.available()).isFalse();
        assertThat(response.courses()).isEmpty();
        assertThat(response.lastSyncedAt()).isNull();
    }
}
