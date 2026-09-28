package com.serinder.ecampus.progress;

import com.serinder.auth.UserRepository;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/ecampus/learning-progress")
class EcampusLearningProgressController {
    private final EcampusLearningProgressService learningProgress;
    private final UserRepository users;

    EcampusLearningProgressController(
            EcampusLearningProgressService learningProgress,
            UserRepository users) {
        this.learningProgress = learningProgress;
        this.users = users;
    }

    @GetMapping
    EcampusLearningProgressListResponse list(Authentication authentication) {
        String email = authentication.getName().trim().toLowerCase(Locale.ROOT);
        UUID userId = users.findByEmail(email)
                .orElseThrow(() -> new UsernameNotFoundException("User not found"))
                .getId();
        return learningProgress.list(userId);
    }
}
