package com.serinder.recurrence;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface RecurringScheduleRepository extends Repository<RecurringSchedule, UUID> {
    <S extends RecurringSchedule> S saveAndFlush(S schedule);
    Optional<RecurringSchedule> findByIdAndUserId(UUID id, UUID userId);
    List<RecurringSchedule> findByUserIdOrderByFirstDateAsc(UUID userId);
    void deleteByIdAndUserId(UUID id, UUID userId);
}
