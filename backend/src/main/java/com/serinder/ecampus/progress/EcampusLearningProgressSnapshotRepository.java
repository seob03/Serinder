package com.serinder.ecampus.progress;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

interface EcampusLearningProgressSnapshotRepository
        extends JpaRepository<EcampusLearningProgressSnapshot, UUID> {
    List<EcampusLearningProgressSnapshot> findAllByUserIdOrderByCourseNameAsc(UUID userId);

    @Modifying
    @Query("delete from EcampusLearningProgressSnapshot snapshot where snapshot.userId = :userId")
    int deleteAllByUserId(@Param("userId") UUID userId);
}
