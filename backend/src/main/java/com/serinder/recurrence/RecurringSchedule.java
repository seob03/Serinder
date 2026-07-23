package com.serinder.recurrence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;

@Entity
@Table(name = "recurring_schedules")
public class RecurringSchedule {
    public enum DeadlineMode { FIXED_DATE, RELATIVE }
    public enum RelativeUnit { DAY, WEEK }

    @Id private UUID id;
    @Column(name = "user_id", nullable = false) private UUID userId;
    @Column(name = "base_title", nullable = false, length = 500) private String baseTitle;
    @Column(name = "first_date", nullable = false) private LocalDate firstDate;
    @Column(name = "interval_weeks", nullable = false) private int intervalWeeks;
    @Column(name = "repeat_until", nullable = false) private LocalDate repeatUntil;
    @Enumerated(EnumType.STRING)
    @Column(name = "deadline_mode", nullable = false, length = 16) private DeadlineMode deadlineMode;
    @Column(name = "fixed_deadline") private LocalDate fixedDeadline;
    @Column(name = "relative_amount") private Integer relativeAmount;
    @Enumerated(EnumType.STRING)
    @Column(name = "relative_unit", length = 8) private RelativeUnit relativeUnit;
    @Column(nullable = false, length = 7) private String color;
    @Column(nullable = false) private boolean important;
    @Column(columnDefinition = "text") private String note;
    @Column(name = "created_at", nullable = false) private Instant createdAt;
    @Column(name = "updated_at", nullable = false) private Instant updatedAt;

    protected RecurringSchedule() {}

    public RecurringSchedule(
            UUID id, UUID userId, String baseTitle, LocalDate firstDate, int intervalWeeks,
            LocalDate repeatUntil, DeadlineMode deadlineMode, LocalDate fixedDeadline,
            Integer relativeAmount, RelativeUnit relativeUnit, String color, boolean important,
            String note, Instant now) {
        this.id = id;
        this.userId = userId;
        update(baseTitle, firstDate, intervalWeeks, repeatUntil, deadlineMode, fixedDeadline,
                relativeAmount, relativeUnit, color, important, note, now);
        this.createdAt = now;
    }

    public void update(
            String baseTitle, LocalDate firstDate, int intervalWeeks, LocalDate repeatUntil,
            DeadlineMode deadlineMode, LocalDate fixedDeadline, Integer relativeAmount,
            RelativeUnit relativeUnit, String color, boolean important, String note, Instant now) {
        this.baseTitle = baseTitle;
        this.firstDate = firstDate;
        this.intervalWeeks = intervalWeeks;
        this.repeatUntil = repeatUntil;
        this.deadlineMode = deadlineMode;
        this.fixedDeadline = fixedDeadline;
        this.relativeAmount = relativeAmount;
        this.relativeUnit = relativeUnit;
        this.color = color;
        this.important = important;
        this.note = note;
        this.updatedAt = now;
    }

    public LocalDate occurrenceDate(int occurrenceNumber) {
        return firstDate.plusWeeks((long) (occurrenceNumber - 1) * intervalWeeks);
    }

    public LocalDate deadlineFor(LocalDate start) {
        if (deadlineMode == DeadlineMode.FIXED_DATE) return fixedDeadline;
        return relativeUnit == RelativeUnit.DAY
                ? start.plusDays(relativeAmount)
                : start.plusWeeks(relativeAmount);
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getBaseTitle() { return baseTitle; }
    public LocalDate getFirstDate() { return firstDate; }
    public int getIntervalWeeks() { return intervalWeeks; }
    public LocalDate getRepeatUntil() { return repeatUntil; }
    public DeadlineMode getDeadlineMode() { return deadlineMode; }
    public LocalDate getFixedDeadline() { return fixedDeadline; }
    public Integer getRelativeAmount() { return relativeAmount; }
    public RelativeUnit getRelativeUnit() { return relativeUnit; }
    public String getColor() { return color; }
    public boolean isImportant() { return important; }
    public String getNote() { return note; }
}
