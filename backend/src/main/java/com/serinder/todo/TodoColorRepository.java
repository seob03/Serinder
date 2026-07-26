package com.serinder.todo;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

interface TodoColorRepository extends Repository<TodoColor, UUID> {
    <S extends TodoColor> S saveAndFlush(S color);
    <S extends TodoColor> List<S> saveAllAndFlush(Iterable<S> colors);
    List<TodoColor> findAllByUserIdOrderByDisplayOrderAscIdAsc(UUID userId);
    Optional<TodoColor> findByIdAndUserId(UUID id, UUID userId);
    boolean existsByUserIdAndColor(UUID userId, String color);
    void deleteByIdAndUserId(UUID id, UUID userId);
}
