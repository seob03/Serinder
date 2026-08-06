package com.serinder.todo;

import com.serinder.auth.UserRepository;
import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class TodoColorService {
    private static final List<DefaultColor> DEFAULTS = List.of(
            new DefaultColor("#7B2336", "기본 색상 1"),
            new DefaultColor("#2563EB", "기본 색상 2"));

    private final TodoColorRepository colors;
    private final UserRepository users;

    TodoColorService(TodoColorRepository colors, UserRepository users) {
        this.colors = colors;
        this.users = users;
    }

    @Transactional
    public List<Response> all(UUID userId) {
        lockUser(userId);
        ensureDefaults(userId);
        return responses(colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId));
    }

    @Transactional
    public Response create(UUID userId, String label, String color) {
        lockUser(userId);
        ensureDefaults(userId);
        String normalizedLabel = requireLabel(label);
        String normalized = TodoColorPalette.require(color);
        if (colors.existsByUserIdAndColor(userId, normalized)) {
            throw new TodoColorAlreadyExistsException();
        }
        List<TodoColor> existing = colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId);
        int displayOrder = existing.stream().mapToInt(TodoColor::getDisplayOrder).max().orElse(-1) + 1;
        TodoColor created = new TodoColor(
                UUID.randomUUID(), userId, normalized, normalizedLabel, displayOrder, Instant.now());
        try {
            return Response.from(colors.saveAndFlush(created));
        } catch (DataIntegrityViolationException exception) {
            throw new TodoColorAlreadyExistsException();
        }
    }

    @Transactional
    public Response update(UUID userId, UUID colorId, String label, String color) {
        lockUser(userId);
        TodoColor owned = colors.findByIdAndUserId(colorId, userId)
                .orElseThrow(ResourceNotFoundException::new);
        String normalized = TodoColorPalette.require(color);
        if (!owned.getColor().equals(normalized) && colors.existsByUserIdAndColor(userId, normalized)) {
            throw new TodoColorAlreadyExistsException();
        }
        owned.update(requireLabel(label), normalized, Instant.now());
        try {
            return Response.from(colors.saveAndFlush(owned));
        } catch (DataIntegrityViolationException exception) {
            throw new TodoColorAlreadyExistsException();
        }
    }

    @Transactional
    public void delete(UUID userId, UUID colorId) {
        lockUser(userId);
        TodoColor color = colors.findByIdAndUserId(colorId, userId).orElseThrow(ResourceNotFoundException::new);
        if (colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId).size() <= 1) {
            throw new RequestValidationException("MINIMUM_TODO_COLOR", "At least one todo color is required");
        }
        colors.deleteByIdAndUserId(colorId, userId);
    }

    private void ensureDefaults(UUID userId) {
        List<TodoColor> existing = colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId);
        if (!existing.isEmpty()) return;

        Instant now = Instant.now();
        for (int index = 0; index < DEFAULTS.size(); index++) {
            DefaultColor color = DEFAULTS.get(index);
            colors.saveAndFlush(new TodoColor(
                    UUID.randomUUID(), userId, color.color(), color.label(), index, now));
        }
    }

    private String requireLabel(String label) {
        if (label == null || label.isBlank() || label.trim().length() > 100) {
            throw new RequestValidationException("VALIDATION_ERROR", "Color label is required");
        }
        return label.trim();
    }

    private void lockUser(UUID userId) {
        users.findByIdForUpdate(userId).orElseThrow(ResourceNotFoundException::new);
    }

    private List<Response> responses(List<TodoColor> colors) {
        return colors.stream().map(Response::from).toList();
    }

    private record DefaultColor(String color, String label) {}

    record Response(
            UUID id, String color, String label, int displayOrder,
            Instant createdAt, Instant updatedAt) {
        static Response from(TodoColor color) {
            return new Response(color.getId(), color.getColor(), color.getLabel(),
                    color.getDisplayOrder(), color.getCreatedAt(), color.getUpdatedAt());
        }
    }
}
