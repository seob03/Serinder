package com.serinder.todo;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface TodoFolderRepository extends Repository<TodoFolder, UUID> {
    <S extends TodoFolder> S saveAndFlush(S folder);
    List<TodoFolder> findAllByUserIdOrderByNameAsc(UUID userId);
    Optional<TodoFolder> findByIdAndUserId(UUID id, UUID userId);
    void deleteByIdAndUserId(UUID id, UUID userId);
}
