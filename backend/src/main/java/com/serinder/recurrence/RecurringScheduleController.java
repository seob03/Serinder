package com.serinder.recurrence;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.time.LocalDate;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/recurring-schedules")
class RecurringScheduleController {
    private final RecurringScheduleService service;
    private final UserRepository users;

    RecurringScheduleController(RecurringScheduleService service, UserRepository users) {
        this.service = service;
        this.users = users;
    }

    @GetMapping
    List<RecurringScheduleService.Response> list(Authentication authentication) {
        return service.list(userId(authentication));
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    RecurringScheduleService.Response create(
            @Valid @RequestBody Request request, Authentication authentication) {
        return service.create(userId(authentication), request.command());
    }

    @PatchMapping("/{scheduleId}")
    RecurringScheduleService.Response update(
            @PathVariable UUID scheduleId,
            @Valid @RequestBody Request request,
            Authentication authentication) {
        return service.update(userId(authentication), scheduleId, request.command());
    }

    @DeleteMapping("/{scheduleId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable UUID scheduleId, Authentication authentication) {
        service.delete(userId(authentication), scheduleId);
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record Request(
            @NotBlank @Size(max = 200) String baseTitle,
            @NotNull LocalDate firstDate,
            @Positive int intervalWeeks,
            @NotNull LocalDate repeatUntil,
            @NotNull RecurringSchedule.DeadlineMode deadlineMode,
            LocalDate fixedDeadline,
            Integer relativeAmount,
            RecurringSchedule.RelativeUnit relativeUnit,
            String color,
            Boolean important,
            @Size(max = 2000) String note) {
        RecurringScheduleService.Command command() {
            return new RecurringScheduleService.Command(
                    baseTitle, firstDate, intervalWeeks, repeatUntil, deadlineMode, fixedDeadline,
                    relativeAmount, relativeUnit, color, Boolean.TRUE.equals(important), note);
        }
    }
}
