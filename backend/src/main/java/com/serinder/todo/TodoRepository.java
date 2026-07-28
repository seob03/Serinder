package com.serinder.todo;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface TodoRepository extends Repository<PersonalTodo, UUID> {
    <S extends PersonalTodo> S save(S todo);
    <S extends PersonalTodo> S saveAndFlush(S todo);
    Optional<PersonalTodo> findByIdAndUserId(UUID id, UUID userId);
    List<PersonalTodo> findByUserId(UUID userId);
    List<PersonalTodo> findByRecurringScheduleIdOrderByOccurrenceNumberAsc(UUID recurringScheduleId);
    @Query("""
            select coalesce(max(todo.displayOrder), -1) + 1
            from PersonalTodo todo
            where todo.userId = :userId
            """)
    int findNextDisplayOrderByUserId(@Param("userId") UUID userId);

    @Query("""
            select todo from PersonalTodo todo
            where todo.userId = :userId
              and todo.dueAt < :to
              and ((todo.endsAt is not null and todo.endsAt > :from)
                   or (todo.endsAt is null and todo.dueAt >= :from))
            """)
    List<PersonalTodo> findOverlappingCalendarRangeByUserId(
            @Param("userId") UUID userId, @Param("from") Instant from, @Param("to") Instant to);

    List<PersonalTodo> findByUserIdAndDueAtGreaterThanEqualAndDueAtLessThan(
            UUID userId, Instant from, Instant to);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("""
            update PersonalTodo todo set todo.folderId = null
            where todo.userId = :userId and todo.folderId = :folderId
            """)
    int clearStoredFolder(@Param("userId") UUID userId, @Param("folderId") UUID folderId);

    void deleteByIdAndUserId(UUID id, UUID userId);
    void deleteById(UUID id);
}
