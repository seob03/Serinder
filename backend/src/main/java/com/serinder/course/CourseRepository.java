package com.serinder.course;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface CourseRepository extends Repository<Course, UUID> {
    <S extends Course> S save(S course);
    <S extends Course> S saveAndFlush(S course);
    Optional<Course> findByIdAndUserId(UUID id, UUID userId);
    Optional<Course> findByUserIdAndNormalizedName(UUID userId, String normalizedName);
    List<Course> findAllByUserIdOrderByNameAsc(UUID userId);
}
