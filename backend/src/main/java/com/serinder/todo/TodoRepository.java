package com.serinder.todo;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface TodoRepository extends Repository<PersonalTodo, UUID> {
    <S extends PersonalTodo> S save(S todo);
    <S extends PersonalTodo> S saveAndFlush(S todo);
    Optional<PersonalTodo> findByIdAndUserId(UUID id, UUID userId);
    List<PersonalTodo> findByUserIdAndDueAtGreaterThanEqualAndDueAtLessThan(
            UUID userId, Instant from, Instant to);
    void deleteByIdAndUserId(UUID id, UUID userId);
}
