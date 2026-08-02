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
    private final EcampusScheduleConnectionService scheduleConnections;
    private final EcampusDocumentSyncService documentSync;
    private final UserRepository users;

    EcampusSyncController(
            EcampusScheduleConnectionService scheduleConnections,
            EcampusDocumentSyncService documentSync,
            UserRepository users) {
        this.scheduleConnections = scheduleConnections;
        this.documentSync = documentSync;
        this.users = users;
    }

    @PostMapping("/schedules/connect")
    EcampusScheduleConnectionResponse connectSchedule(
            @Valid @RequestBody EcampusSyncRequest request,
            Authentication authentication) {
        return scheduleConnections.connect(
                userId(authentication),
                request.getStudentId(),
                request.getPassword());
    }

    @PostMapping("/documents/sync")
    EcampusDocumentSyncResponse syncDocuments(
            @Valid @RequestBody EcampusSyncRequest request,
            Authentication authentication) {
        return documentSync.sync(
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
