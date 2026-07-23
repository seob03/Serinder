package com.serinder.recurrence;

import java.util.List;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface RecurringScheduleExclusionRepository
        extends Repository<RecurringScheduleExclusion, RecurringScheduleExclusion.Key> {
    <S extends RecurringScheduleExclusion> S save(S exclusion);
    List<RecurringScheduleExclusion> findByScheduleIdAndUserId(UUID scheduleId, UUID userId);
}
