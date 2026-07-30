package com.serinder.ai;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/ai")
class AiController {
    private final RagAnswerService answers;
    private final UserRepository users;

    AiController(RagAnswerService answers, UserRepository users) {
        this.answers = answers;
        this.users = users;
    }

    @PostMapping("/questions")
    AiQuestionResponse ask(
            @Valid @RequestBody AiQuestionRequest request,
            Authentication authentication) {
        AiAnswer answer = answers.answer(
                userId(authentication), request.question().strip());
        return AiQuestionResponse.from(answer);
    }

    private UUID userId(Authentication authentication) {
        String email = authentication.getName().trim().toLowerCase(Locale.ROOT);
        return users.findByEmail(email)
                .orElseThrow(() -> new UsernameNotFoundException("User not found"))
                .getId();
    }
}
