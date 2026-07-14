package com.serinder.calendarimport;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface ImportHistoryRepository extends Repository<ImportHistory, UUID> {
    <S extends ImportHistory> S save(S history);
    <S extends ImportHistory> S saveAndFlush(S history);
    Optional<ImportHistory> findByIdAndUserId(UUID id, UUID userId);
    List<ImportHistory> findAllByUserIdOrderByImportedAtDesc(UUID userId);
}
