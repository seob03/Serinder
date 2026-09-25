package com.serinder.calendarimport;

import com.serinder.calendarimport.model.ImportResult;
import com.serinder.calendarimport.model.ParsedCalendar;
import com.serinder.calendarimport.model.ParsedEvent;
import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import com.serinder.ecampus.EcampusCourseCatalog;
import com.serinder.event.EventRepository;
import com.serinder.event.ImportedEvent;
import java.io.InputStream;
import java.time.Instant;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CalendarImportTransactionService {
    private static final String DEFAULT_COLOR = "#2563EB";
    private static final Pattern ECAMPUS_CATEGORY = Pattern.compile(
            "^\\d{4}_\\d{2}_[^_]+_[^_]+_([^_]+)_U$");
    private static final Pattern ECAMPUS_COURSE_CODE = Pattern.compile(
            "(?:^|_U_)\\d{4}_\\d{2}_([^_]+)_([^_]+)_[^_]+(?=_U(?:_|$))");
    private static final Pattern DASHBOARD_COURSE_CODE = Pattern.compile(
            "(?<!\\d)(\\d{6})\\s*(?:[-_]\\s*(\\d{3})|\\(\\s*(\\d{3})\\s*\\))(?!\\d)");
    private static final Pattern COURSE_METADATA_START = Pattern.compile(
            "\\s+\\((?:\\d{6}-\\d{3}|\\d{6}\\(\\d{3}\\))");

    private final IcsParser parser;
    private final CourseRepository courses;
    private final EventRepository events;
    private final JdbcTemplate jdbc;
    private final ImportedEventTitleExtractor titleExtractor;
    private final EcampusCourseCatalog courseCatalog;

    CalendarImportTransactionService(
            IcsParser parser,
            CourseRepository courses,
            EventRepository events,
            JdbcTemplate jdbc,
            ImportedEventTitleExtractor titleExtractor,
            EcampusCourseCatalog courseCatalog) {
        this.parser = parser;
        this.courses = courses;
        this.events = events;
        this.jdbc = jdbc;
        this.titleExtractor = titleExtractor;
        this.courseCatalog = courseCatalog;
    }

    @Transactional
    public ImportResult importSnapshot(
            UUID userId,
            UUID historyId,
            InputStream input,
            MissingEventPolicy missingEventPolicy) {
        Objects.requireNonNull(missingEventPolicy, "missingEventPolicy");
        acquireLock(userId);
        ParsedCalendar calendar = parser.parse(input);
        if (calendar.events().isEmpty()) {
            throw new InvalidCalendarException("EMPTY_CALENDAR");
        }

        Map<String, ParsedEvent> snapshot = new LinkedHashMap<>();
        calendar.events().forEach(event -> snapshot.put(event.uid(), event));
        Instant now = Instant.now();
        Map<String, EcampusCourseCatalog.CourseMapping> courseMappings =
                new LinkedHashMap<>(courseCatalog.coursesByExternalId(userId));
        Map<String, Course> resolvedCourses = new HashMap<>();
        int created = 0;
        int updated = 0;
        int restored = 0;

        for (ParsedEvent source : snapshot.values()) {
            ImportedEvent existing = events.findByUserIdAndSourceUid(userId, source.uid()).orElse(null);
            Course course = resolvedCourses.computeIfAbsent(
                    source.category(),
                    category -> course(userId, category, courseMappings, now));
            if (existing == null) {
                ImportedEvent createdEvent = new ImportedEvent(
                        UUID.randomUUID(), userId, course.getId(), source.uid(), source.summary(),
                        source.description(), source.startsAt(), source.endsAt(), source.allDay(),
                        source.sourceLastModified(), ImportedEvent.SourceStatus.ACTIVE, historyId, now);
                enrichTitle(createdEvent, source, now);
                events.save(createdEvent);
                created++;
                continue;
            }

            boolean wasArchived = existing.getSourceStatus() == ImportedEvent.SourceStatus.ARCHIVED;
            boolean changed = existing.applySource(
                    course.getId(), source.summary(), source.description(), source.startsAt(), source.endsAt(),
                    source.allDay(), source.sourceLastModified(), historyId, now);
            changed |= enrichTitle(existing, source, now);
            events.save(existing);
            if (wasArchived) {
                restored++;
            } else if (changed) {
                updated++;
            }
        }

        Set<String> presentUids = snapshot.keySet();
        int archived = archiveLegacyProgressStops(userId, now);
        if (missingEventPolicy == MissingEventPolicy.ARCHIVE_MISSING) {
            for (ImportedEvent existing :
                    events.findByUserIdAndSourceStatus(
                            userId, ImportedEvent.SourceStatus.ACTIVE)) {
                if (!presentUids.contains(existing.getSourceUid())) {
                    existing.archive(now);
                    events.save(existing);
                    archived++;
                }
            }
        }

        return new ImportResult(
                snapshot.size(),
                created, updated, archived, restored,
                calendar.skipped().size(), calendar.skipped());
    }

    private boolean enrichTitle(ImportedEvent event, ParsedEvent source, Instant now) {
        if (!titleExtractor.supports(source.summary()) || event.isTitleEnrichmentAttempted()) {
            return false;
        }
        ImportedEventTitleExtractor.Extraction extraction =
                titleExtractor.extract(source.description());
        if (!extraction.completed()) {
            return false;
        }
        return event.applyTitleEnrichment(
                extraction.displayTitle(), extraction.evidence(), now);
    }

    private int archiveLegacyProgressStops(UUID userId, Instant now) {
        int archived = 0;
        for (ImportedEvent existing : events.findByUserIdAndSourceStatus(
                userId, ImportedEvent.SourceStatus.ACTIVE)) {
            if (!IcsParser.isProgressStopSummary(existing.getSummary())) continue;
            existing.archive(now);
            events.save(existing);
            archived++;
        }
        return archived;
    }

    private Course course(
            UUID userId,
            String name,
            Map<String, EcampusCourseCatalog.CourseMapping> courseMappings,
            Instant now) {
        String sourceName = name.trim();
        Map.Entry<String, EcampusCourseCatalog.CourseMapping> mappingEntry =
                courseMapping(sourceName, courseMappings);
        String externalCourseId = mappingEntry == null ? null : mappingEntry.getKey();
        EcampusCourseCatalog.CourseMapping mapping =
                mappingEntry == null ? null : mappingEntry.getValue();
        String displayName = mapping == null || mapping.courseName().isBlank()
                ? sourceName
                : displayCourseName(mapping.courseName());
        String normalizedName = displayName.toLowerCase(Locale.ROOT);
        Course target = courses.findByUserIdAndNormalizedName(userId, normalizedName)
                .orElse(null);
        if (mapping == null) {
            return target != null
                    ? target
                    : courses.save(new Course(
                            UUID.randomUUID(), userId, displayName, normalizedName, DEFAULT_COLOR, now));
        }

        Course linked = mapping.courseId() == null
                ? null
                : courses.findByIdAndUserId(mapping.courseId(), userId).orElse(null);
        if (linked != null) {
            Course saved = target == null || target.getId().equals(linked.getId())
                    ? renameCourse(linked, displayName, normalizedName, now)
                    : linked;
            assignCourse(userId, externalCourseId, saved.getId(), courseMappings);
            return saved;
        }

        String normalizedSource = sourceName.toLowerCase(Locale.ROOT);
        Course sourceCourse = courses.findByUserIdAndNormalizedName(userId, normalizedSource)
                .orElse(null);
        if (sourceCourse != null) {
            Course saved = target == null || target.getId().equals(sourceCourse.getId())
                    ? renameCourse(sourceCourse, displayName, normalizedName, now)
                    : sourceCourse;
            assignCourse(userId, externalCourseId, saved.getId(), courseMappings);
            return saved;
        }
        if (target != null) {
            assignCourse(userId, externalCourseId, target.getId(), courseMappings);
            return target;
        }
        Course saved = courses.save(new Course(
                UUID.randomUUID(), userId, displayName, normalizedName, DEFAULT_COLOR, now));
        assignCourse(userId, externalCourseId, saved.getId(), courseMappings);
        return saved;
    }

    private String displayCourseName(String courseName) {
        String normalized = courseName.strip();
        Matcher metadata = COURSE_METADATA_START.matcher(normalized);
        return metadata.find()
                ? normalized.substring(0, metadata.start()).strip()
                : normalized;
    }

    private void assignCourse(
            UUID userId,
            String externalCourseId,
            UUID courseId,
            Map<String, EcampusCourseCatalog.CourseMapping> courseMappings) {
        courseCatalog.assignCourse(userId, externalCourseId, courseId);
        EcampusCourseCatalog.CourseMapping mapping = courseMappings.get(externalCourseId);
        if (mapping != null) {
            courseMappings.put(externalCourseId, new EcampusCourseCatalog.CourseMapping(
                    mapping.courseName(), courseId));
        }
    }

    private Course renameCourse(
            Course course,
            String displayName,
            String normalizedName,
            Instant now) {
        return course.rename(displayName, normalizedName, now)
                ? courses.save(course)
                : course;
    }

    private Map.Entry<String, EcampusCourseCatalog.CourseMapping> courseMapping(
            String sourceName,
            Map<String, EcampusCourseCatalog.CourseMapping> courseMappings) {
        Set<CourseCode> sourceCodes = courseCodes(sourceName);
        Map<String, EcampusCourseCatalog.CourseMapping> matches = new LinkedHashMap<>();
        for (Map.Entry<String, EcampusCourseCatalog.CourseMapping> entry : courseMappings.entrySet()) {
            Set<CourseCode> dashboardCodes = dashboardCourseCodes(entry.getValue().courseName());
            if (sourceCodes.stream().anyMatch(dashboardCodes::contains)) {
                matches.put(entry.getKey(), entry.getValue());
            }
        }
        if (matches.size() == 1) {
            return matches.entrySet().iterator().next();
        }
        if (matches.size() > 1) {
            return null;
        }

        String externalCourseId = externalCourseId(sourceName);
        EcampusCourseCatalog.CourseMapping direct = externalCourseId == null
                ? null
                : courseMappings.get(externalCourseId);
        return direct == null ? null : Map.entry(externalCourseId, direct);
    }

    private Set<CourseCode> courseCodes(String sourceName) {
        Set<CourseCode> result = new LinkedHashSet<>();
        Matcher matcher = ECAMPUS_COURSE_CODE.matcher(sourceName);
        while (matcher.find()) {
            result.add(new CourseCode(matcher.group(1), matcher.group(2)));
        }
        return Set.copyOf(result);
    }

    private Set<CourseCode> dashboardCourseCodes(String courseName) {
        Set<CourseCode> result = new LinkedHashSet<>();
        if (courseName == null || courseName.isBlank()) {
            return result;
        }
        Matcher matcher = DASHBOARD_COURSE_CODE.matcher(courseName);
        while (matcher.find()) {
            String section = matcher.group(2) == null ? matcher.group(3) : matcher.group(2);
            result.add(new CourseCode(matcher.group(1), section));
        }
        return Set.copyOf(result);
    }

    private String externalCourseId(String sourceName) {
        Matcher matcher = ECAMPUS_CATEGORY.matcher(sourceName);
        if (!matcher.matches()) {
            return null;
        }
        return matcher.group(1);
    }

    private record CourseCode(String subject, String section) {}

    private void acquireLock(UUID userId) {
        Boolean acquired = jdbc.queryForObject(
                "select pg_try_advisory_xact_lock(hashtextextended(?, 0))",
                Boolean.class,
                userId.toString());
        if (!Boolean.TRUE.equals(acquired)) {
            throw new ConcurrentImportException();
        }
    }
}
