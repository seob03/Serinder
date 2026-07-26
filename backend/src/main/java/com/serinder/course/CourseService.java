package com.serinder.course;

import com.serinder.common.ResourceNotFoundException;
import com.serinder.todo.TodoColorPalette;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CourseService {
    private final CourseRepository courses;

    CourseService(CourseRepository courses) { this.courses = courses; }

    @Transactional(readOnly = true)
    public List<CourseResponse> all(UUID userId) {
        return courses.findAllByUserIdOrderByNameAsc(userId).stream().map(CourseResponse::from).toList();
    }

    @Transactional
    public CourseResponse updateColor(UUID userId, UUID courseId, String color) {
        Course course = courses.findByIdAndUserId(courseId, userId).orElseThrow(ResourceNotFoundException::new);
        course.updateColor(TodoColorPalette.require(color), Instant.now());
        return CourseResponse.from(courses.saveAndFlush(course));
    }

    public record CourseResponse(UUID id, String name, String color) {
        static CourseResponse from(Course course) {
            return new CourseResponse(course.getId(), course.getName(), course.getColor());
        }
    }
}
