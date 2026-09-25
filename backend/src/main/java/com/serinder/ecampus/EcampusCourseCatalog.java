package com.serinder.ecampus;

import com.serinder.ecampus.rag.parser.EcampusCourseLink;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class EcampusCourseCatalog {
    private final EcampusCourseMappingRepository mappings;

    EcampusCourseCatalog(EcampusCourseMappingRepository mappings) {
        this.mappings = mappings;
    }

    @Transactional
    public void remember(UUID userId, List<EcampusCourseLink> courses) {
        Instant now = Instant.now();
        for (EcampusCourseLink course : courses) {
            EcampusCourseMapping mapping = mappings
                    .findByUserIdAndExternalCourseId(userId, course.externalCourseId())
                    .orElseGet(() -> new EcampusCourseMapping(
                            UUID.randomUUID(), userId, course.externalCourseId(), course.courseName(), now));
            mapping.rename(course.courseName(), now);
            mappings.save(mapping);
        }
    }

    @Transactional(readOnly = true)
    public Map<String, String> namesByExternalId(UUID userId) {
        Map<String, String> result = new LinkedHashMap<>();
        for (EcampusCourseMapping mapping : mappings.findAllByUserId(userId)) {
            result.put(mapping.getExternalCourseId(), mapping.getCourseName());
        }
        return Map.copyOf(result);
    }

    @Transactional(readOnly = true)
    public Map<String, CourseMapping> coursesByExternalId(UUID userId) {
        Map<String, CourseMapping> result = new LinkedHashMap<>();
        for (EcampusCourseMapping mapping : mappings.findAllByUserId(userId)) {
            result.put(mapping.getExternalCourseId(), new CourseMapping(
                    mapping.getCourseName(), mapping.getCourseId()));
        }
        return Map.copyOf(result);
    }

    @Transactional
    public void assignCourse(UUID userId, String externalCourseId, UUID courseId) {
        mappings.findByUserIdAndExternalCourseId(userId, externalCourseId)
                .ifPresent(mapping -> {
                    if (mapping.assignCourse(courseId, Instant.now())) {
                        mappings.save(mapping);
                    }
                });
    }

    public record CourseMapping(String courseName, UUID courseId) {}
}
