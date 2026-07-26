package com.serinder.todo;

import com.serinder.auth.UserRepository;
import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.util.HashSet;
import java.util.List;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
class TodoColorService {
    private static final List<BuiltInColor> BUILT_INS = List.of(
            new BuiltInColor("#DB2777", "Pink"),
            new BuiltInColor("#CA8A04", "Yellow"),
            new BuiltInColor("#16A34A", "Green"),
            new BuiltInColor("#2563EB", "Blue"));

    private final TodoColorRepository colors;
    private final UserRepository users;

    TodoColorService(TodoColorRepository colors, UserRepository users) {
        this.colors = colors;
        this.users = users;
    }

    @Transactional
    public List<Response> all(UUID userId) {
        lockUser(userId);
        ensureBuiltIns(userId);
        return responses(colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId));
    }

    @Transactional
    public Response create(UUID userId, String color) {
        lockUser(userId);
        ensureBuiltIns(userId);
        String normalized = TodoColorPalette.require(color);
        if (colors.existsByUserIdAndColor(userId, normalized)) {
            throw new TodoColorAlreadyExistsException();
        }
        List<TodoColor> existing = colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId);
        int displayOrder = existing.stream().mapToInt(TodoColor::getDisplayOrder).max().orElse(-1) + 1;
        TodoColor created = new TodoColor(
                UUID.randomUUID(), userId, normalized, null, false, displayOrder, Instant.now());
        try {
            return Response.from(colors.saveAndFlush(created));
        } catch (DataIntegrityViolationException exception) {
            throw new TodoColorAlreadyExistsException();
        }
    }

    @Transactional
    public List<Response> reorder(UUID userId, List<UUID> ids) {
        lockUser(userId);
        ensureBuiltIns(userId);
        List<TodoColor> owned = colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId);
        if (ids.size() != owned.size() || new HashSet<>(ids).size() != ids.size()
                || !new HashSet<>(ids).equals(owned.stream().map(TodoColor::getId).collect(Collectors.toSet()))) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "Color order must contain every owned color once");
        }
        var byId = owned.stream().collect(Collectors.toMap(TodoColor::getId, color -> color));
        Instant now = Instant.now();
        for (int index = 0; index < ids.size(); index++) {
            byId.get(ids.get(index)).reorder(index, now);
        }
        return responses(colors.saveAllAndFlush(ids.stream().map(byId::get).toList()));
    }

    @Transactional
    public void delete(UUID userId, UUID colorId) {
        lockUser(userId);
        TodoColor color = colors.findByIdAndUserId(colorId, userId).orElseThrow(ResourceNotFoundException::new);
        if (color.isBuiltIn()) {
            throw new RequestValidationException("BUILT_IN_TODO_COLOR", "Built-in todo colors cannot be deleted");
        }
        colors.deleteByIdAndUserId(colorId, userId);
    }

    private void ensureBuiltIns(UUID userId) {
        List<TodoColor> existing = colors.findAllByUserIdOrderByDisplayOrderAscIdAsc(userId);
        var colorsByValue = existing.stream().collect(Collectors.toMap(TodoColor::getColor, color -> color));
        if (BUILT_INS.stream().allMatch(color -> colorsByValue.containsKey(color.color()))) return;

        Instant now = Instant.now();
        for (int index = 0; index < BUILT_INS.size(); index++) {
            BuiltInColor builtIn = BUILT_INS.get(index);
            if (!colorsByValue.containsKey(builtIn.color())) {
                colors.saveAndFlush(new TodoColor(
                        UUID.randomUUID(), userId, builtIn.color(), builtIn.label(), true, index, now));
            }
        }
    }

    private void lockUser(UUID userId) {
        users.findByIdForUpdate(userId).orElseThrow(ResourceNotFoundException::new);
    }

    private List<Response> responses(List<TodoColor> colors) {
        return colors.stream().map(Response::from).toList();
    }

    private record BuiltInColor(String color, String label) {}

    record Response(
            UUID id, String color, String label, boolean builtIn, int displayOrder,
            Instant createdAt, Instant updatedAt) {
        static Response from(TodoColor color) {
            return new Response(color.getId(), color.getColor(), color.getLabel(), color.isBuiltIn(),
                    color.getDisplayOrder(), color.getCreatedAt(), color.getUpdatedAt());
        }
    }
}
