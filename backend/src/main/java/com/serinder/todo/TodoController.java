package com.serinder.todo;

import com.fasterxml.jackson.annotation.JsonSetter;
import com.serinder.auth.UserRepository;
import com.serinder.calendar.CalendarItemResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/todos")
class TodoController {
    private final TodoService service;
    private final UserRepository users;

    TodoController(TodoService service, UserRepository users) {
        this.service = service;
        this.users = users;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    CalendarItemResponse create(@Valid @RequestBody CreateRequest request, Authentication authentication) {
        return service.create(userId(authentication), request.title(), request.note(), request.dueAt(),
                request.endsAt(), request.allDay(), request.color(), Boolean.TRUE.equals(request.important()),
                request.folderId(), request.displayOrder() == null ? 0 : request.displayOrder());
    }

    @PatchMapping("/{todoId}")
    CalendarItemResponse update(
            @PathVariable UUID todoId, @Valid @RequestBody UpdateRequest request, Authentication authentication) {
        return service.update(userId(authentication), todoId, request.getTitle(), request.getNote(),
                request.isNotePresent(), request.getDueAt(), request.getEndsAt(), request.isEndsAtPresent(),
                request.getAllDay(), request.getCompleted(), request.getColor(), request.getImportant(),
                request.getFolderId(), request.isFolderIdPresent(), request.getDisplayOrder());
    }

    @DeleteMapping("/{todoId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable UUID todoId, Authentication authentication) {
        service.delete(userId(authentication), todoId);
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record CreateRequest(
            @NotBlank @Size(max = 200) String title,
            @Size(max = 2000) String note,
            @NotBlank String dueAt,
            String endsAt,
            @NotNull Boolean allDay,
            String color,
            Boolean important,
            UUID folderId,
            @Min(0) Integer displayOrder) {}

    static final class UpdateRequest {
        private String title;
        private String note;
        private boolean notePresent;
        private String dueAt;
        private String endsAt;
        private boolean endsAtPresent;
        private Boolean allDay;
        private Boolean completed;
        private String color;
        private Boolean important;
        private UUID folderId;
        private boolean folderIdPresent;
        private Integer displayOrder;

        @Size(min = 1, max = 200)
        @Pattern(regexp = ".*\\S.*")
        public String getTitle() { return title; }
        public void setTitle(String title) { this.title = title; }

        @Size(max = 2000)
        public String getNote() { return note; }
        @JsonSetter("note")
        public void setNote(String note) { this.note = note; this.notePresent = true; }
        public boolean isNotePresent() { return notePresent; }

        public String getDueAt() { return dueAt; }
        public void setDueAt(String dueAt) { this.dueAt = dueAt; }
        public String getEndsAt() { return endsAt; }
        @JsonSetter("endsAt")
        public void setEndsAt(String endsAt) { this.endsAt = endsAt; this.endsAtPresent = true; }
        public boolean isEndsAtPresent() { return endsAtPresent; }
        public Boolean getAllDay() { return allDay; }
        public void setAllDay(Boolean allDay) { this.allDay = allDay; }
        public Boolean getCompleted() { return completed; }
        public void setCompleted(Boolean completed) { this.completed = completed; }
        public String getColor() { return color; }
        public void setColor(String color) { this.color = color; }
        public Boolean getImportant() { return important; }
        public void setImportant(Boolean important) { this.important = important; }
        public UUID getFolderId() { return folderId; }
        @JsonSetter("folderId")
        public void setFolderId(UUID folderId) { this.folderId = folderId; this.folderIdPresent = true; }
        public boolean isFolderIdPresent() { return folderIdPresent; }
        @Min(0)
        public Integer getDisplayOrder() { return displayOrder; }
        public void setDisplayOrder(Integer displayOrder) { this.displayOrder = displayOrder; }
    }
}
