package com.serinder.ecampus;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/ecampus/notices")
class EcampusNoticeController {
    private final EcampusNoticeService notices;
    private final EcampusNoticeSyncService noticeSync;
    private final UserRepository users;

    EcampusNoticeController(
            EcampusNoticeService notices,
            EcampusNoticeSyncService noticeSync,
            UserRepository users) {
        this.notices = notices;
        this.noticeSync = noticeSync;
        this.users = users;
    }

    @GetMapping
    EcampusNoticeListResponse list(Authentication authentication) {
        return notices.list(userId(authentication));
    }

    @PostMapping("/sync")
    EcampusNoticeSyncResponse sync(
            @Valid @RequestBody EcampusSyncRequest request,
            Authentication authentication) {
        return noticeSync.sync(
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
