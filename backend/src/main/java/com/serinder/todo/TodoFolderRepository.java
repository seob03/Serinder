package com.serinder.todo;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface TodoFolderRepository extends Repository<TodoFolder, UUID> {
    <S extends TodoFolder> S saveAndFlush(S folder);
    <S extends TodoFolder> List<S> saveAllAndFlush(Iterable<S> folders);
    List<TodoFolder> findAllByUserIdOrderByDisplayOrderAscNameAsc(UUID userId);
    Optional<TodoFolder> findByIdAndUserId(UUID id, UUID userId);
    void deleteByIdAndUserId(UUID id, UUID userId);
}
