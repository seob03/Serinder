package com.serinder.ecampus;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/ecampus")
class EcampusSyncController {
    private final EcampusScheduleConnectionService scheduleConnections;
    private final EcampusDocumentSyncService documentSync;
    private final EcampusSyncJobService syncJobs;
    private final UserRepository users;

    EcampusSyncController(
            EcampusScheduleConnectionService scheduleConnections,
            EcampusDocumentSyncService documentSync,
            EcampusSyncJobService syncJobs,
            UserRepository users) {
        this.scheduleConnections = scheduleConnections;
        this.documentSync = documentSync;
        this.syncJobs = syncJobs;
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

    @PostMapping("/schedules/connect-jobs")
    ResponseEntity<EcampusSyncJobResponse> startScheduleConnection(
            @Valid @RequestBody EcampusSyncRequest request,
            Authentication authentication) {
        EcampusSyncJobResponse job = syncJobs.startSchedules(
                userId(authentication), request.getStudentId(), request.getPassword());
        return ResponseEntity.accepted().body(job);
    }

    @PostMapping("/notices/sync-jobs")
    ResponseEntity<EcampusSyncJobResponse> startNoticeSync(
            @Valid @RequestBody EcampusSyncRequest request,
            Authentication authentication) {
        EcampusSyncJobResponse job = syncJobs.startNotices(
                userId(authentication), request.getStudentId(), request.getPassword());
        return ResponseEntity.accepted().body(job);
    }

    @GetMapping("/sync-jobs/{jobId}")
    EcampusSyncJobResponse syncJob(
            @PathVariable UUID jobId,
            Authentication authentication) {
        return syncJobs.get(userId(authentication), jobId);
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
