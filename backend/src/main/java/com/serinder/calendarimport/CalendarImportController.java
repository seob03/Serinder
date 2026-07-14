package com.serinder.calendarimport;

import com.serinder.auth.User;
import com.serinder.auth.UserRepository;
import com.serinder.calendarimport.model.ImportResult;
import java.util.Locale;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/calendar-imports")
class CalendarImportController {
    private final CalendarImportService imports;
    private final UserRepository users;

    CalendarImportController(CalendarImportService imports, UserRepository users) {
        this.imports = imports;
        this.users = users;
    }

    @PostMapping
    ImportResult importCalendar(@RequestParam("file") MultipartFile file, Authentication authentication) {
        String email = authentication.getName().trim().toLowerCase(Locale.ROOT);
        User user = users.findByEmail(email).orElseThrow(() -> new UsernameNotFoundException("User not found"));
        return imports.importCalendar(user.getId(), file);
    }
}
