package com.serinder.course;

import com.serinder.auth.UserRepository;
import com.serinder.course.CourseService.CourseResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.NotNull;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/courses")
class CourseController {
    private final CourseService service;
    private final CourseTodoProgressService todoProgress;
    private final UserRepository users;

    CourseController(
            CourseService service,
            CourseTodoProgressService todoProgress,
            UserRepository users) {
        this.service = service;
        this.todoProgress = todoProgress;
        this.users = users;
    }

    @GetMapping
    List<CourseResponse> all(Authentication authentication) {
        return service.all(userId(authentication));
    }

    @GetMapping("/todo-progress")
    List<CourseTodoProgressResponse> todoProgress(Authentication authentication) {
        return todoProgress.all(userId(authentication));
    }

    @PatchMapping("/{courseId}")
    CourseResponse update(
            @PathVariable UUID courseId, @Valid @RequestBody ColorRequest request, Authentication authentication) {
        return service.updateColor(userId(authentication), courseId, request.color());
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record ColorRequest(@NotNull @Pattern(regexp = "^#[0-9A-Fa-f]{6}$") String color) {}
}
