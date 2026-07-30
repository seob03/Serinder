package com.serinder.ecampus;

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
@RequestMapping("/api/ecampus")
class EcampusSyncController {
    private final EcampusSyncService syncService;
    private final UserRepository users;

    EcampusSyncController(EcampusSyncService syncService, UserRepository users) {
        this.syncService = syncService;
        this.users = users;
    }

    @PostMapping("/sync")
    EcampusSyncResponse sync(
            @Valid @RequestBody EcampusSyncRequest request,
            Authentication authentication) {
        return syncService.sync(
                userId(authentication),
                request.getStudentId(),
                request.getPassword());
    }

    private UUID userId(Authentication authentication) {
        String email = authentication.getName().trim().toLowerCase(Locale.ROOT);
        return users.findByEmail(email)
                .orElseThrow(() -> new UsernameNotFoundException("User not found"))
                .getId();
    }
}
