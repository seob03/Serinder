package com.serinder.calendarsubscription;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface CalendarSubscriptionRepository extends JpaRepository<CalendarSubscription, UUID> {
    Optional<CalendarSubscription> findByUserId(UUID userId);
    List<CalendarSubscription> findAllByActiveTrue();
    void deleteByUserId(UUID userId);
}
