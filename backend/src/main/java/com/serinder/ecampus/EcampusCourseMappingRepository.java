package com.serinder.ecampus;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

interface EcampusCourseMappingRepository extends JpaRepository<EcampusCourseMapping, UUID> {
    List<EcampusCourseMapping> findAllByUserId(UUID userId);

    Optional<EcampusCourseMapping> findByUserIdAndExternalCourseId(
            UUID userId, String externalCourseId);
}
