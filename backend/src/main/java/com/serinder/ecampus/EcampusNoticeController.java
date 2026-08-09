package com.serinder.ecampus;

import com.serinder.auth.UserRepository;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/ecampus/notices")
class EcampusNoticeController {
    private final EcampusNoticeService notices;
    private final UserRepository users;

    EcampusNoticeController(EcampusNoticeService notices, UserRepository users) {
        this.notices = notices;
        this.users = users;
    }

    @GetMapping
    List<EcampusNoticeResponse> list(Authentication authentication) {
        return notices.list(userId(authentication));
    }

    private UUID userId(Authentication authentication) {
        String email = authentication.getName().trim().toLowerCase(Locale.ROOT);
        return users.findByEmail(email)
                .orElseThrow(() -> new UsernameNotFoundException("User not found"))
                .getId();
    }
}
