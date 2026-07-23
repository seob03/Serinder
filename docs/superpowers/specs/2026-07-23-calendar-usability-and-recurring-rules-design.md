# Calendar Usability and Recurring Rules Design

## Goal

Improve Serinder's desktop calendar density, drag behavior, item details, recurring schedule rules, and deletion ergonomics without changing ICS deletion semantics.

## Scope

This change includes:

- a wider, denser sidebar with SVG icons, compact counts, and full-name tooltips;
- a sidebar-bottom profile menu;
- removal of stale drag opacity and preservation of original schedule dates after placement changes;
- a compact monthly layout and non-animated weekly navigation;
- clearer item details, deadlines, buttons, weekly headers, and empty states;
- right-click deletion for personal Todo items only;
- weekly recurring schedules based on a selected weekday;
- permanent exclusion of individually deleted recurring occurrences;
- complete removal of all linked occurrences when a recurring schedule is deleted.

Deleting imported ICS events is explicitly out of scope. Imported events remain completable, movable, and editable through their existing supported state, but cannot be deleted.

## Calendar Date Model

Calendar items expose two distinct dates:

- `originalStartsAt`: the source or user-entered start instant that never changes when an item is moved;
- `startsAt`: the effective rendered start instant after applying a user placement.

Calendar range selection and day placement continue to use the effective date. Item card metadata and detail summaries use `originalStartsAt`. Moving an item from July 11 to July 12 therefore renders it on July 12 while still describing its original start as July 11.

## Recurring Schedule Model

A recurring schedule stores:

- registration start date;
- registration end date;
- selected weekday;
- a fixed weekly interval of one week;
- deadline mode: same day, 1–30 days after the occurrence, or one fixed date;
- existing title, color, importance, and note fields.

For a schedule whose registration start date is not the selected weekday, the first occurrence is the first selected weekday after the registration start. Occurrences continue weekly through the registration end date, inclusively.

Existing recurring schedules are migrated by treating their current first occurrence date as the registration start and deriving the weekday from that date. Their interval becomes one week. Existing relative week deadlines are converted to the equivalent day count when no more than 30 days; values above 30 are clamped to 30 for the new UI contract.

### Occurrence exclusion

Deleting one recurring occurrence creates a durable exclusion keyed by schedule and occurrence number, then removes the Todo. Regenerating or editing the schedule skips excluded occurrence numbers.

Deleting a recurring schedule is different: it deletes every Todo still linked to the schedule, including moved, completed, edited, or library-placed occurrences, and then deletes its exclusions and schedule record.

## Sidebar and Profile

The desktop sidebar grows from 15rem to 17rem while reducing internal type size and spacing. Folder, Todo, recurring schedule, and email labels are single-line with ellipsis and native `title` tooltips.

Emoji and text glyph actions are replaced with consistent inline SVG icons:

- folder;
- chevron;
- edit;
- delete;
- profile silhouette;
- close.

Folder counts become compact neutral numeric badges. The sticky sidebar footer contains the ICS integration action, a divider, and the profile row. Clicking the profile row opens an upward popover containing logout. The profile exists whenever the sidebar is open in either monthly or weekly view.

The open-sidebar close control uses only a visually centered chevron without a circular background. The closed-sidebar bookmark opener remains.

## Drag and Placement Behavior

The dragged card is no longer faded. Shared drag state is cleared on drop, drag end, view changes, and item collection changes so DOM relocation cannot preserve a stale dragging visual.

Placement updates change only effective placement information. Optimistic frontend updates do not overwrite the item's original start instant.

## Item Details and Deadlines

Imported-event detail removes the disabled placement-date field. It displays:

- original start date and time;
- deadline date and time when present;
- deadline status.

Personal Todo editing already exposes start and deadline inputs and retains those controls.

Future deadlines render as `마감까지 N일` followed by a separate, smaller muted `(오늘 기준)` label. Same-day and overdue wording retain their existing Korean wording without the today qualifier.

## Context Menu Deletion

Right-clicking a personal Todo opens a small custom context menu on:

- monthly calendar chips;
- daily cards;
- weekly cards;
- Todo library cards.

The menu contains a delete action. Activating it opens the common confirmation UI before calling the existing personal Todo delete API. Imported events never expose this menu.

For recurring Todo occurrences, deletion first records a recurrence exclusion on the server. Ordinary personal Todos are permanently deleted as before.

The context menu closes on outside click, Escape, view changes, successful deletion, and failed deletion. On failure, the item remains visible and an error is shown.

## View and Layout Behavior

Switching between monthly and weekly views clears the selected item, new-item editor, and context menu. Weekly previous/next navigation changes immediately without entrance animation or artificial delay.

The monthly main top padding is reduced so the calendar fits more reliably in one desktop viewport. Sidebar scroll content and the sticky footer remain non-overlapping.

Weekly day columns show the weekday centered at the top and the date number beneath it, aligned for scanning like the monthly weekday row.

Empty calendar columns use `일정이 없습니다.`.

## Button System

Close, cancel, delete, and destructive confirmation controls use shared CSS classes:

- quiet secondary button;
- icon button;
- danger button.

All controls have consistent height, radius, focus ring, hover state, and disabled state. The recurring form close control uses the common icon-button dimensions, and its cancel and save actions have matching geometry.

## Validation and Errors

The backend validates:

- registration end is not before registration start;
- weekday is present;
- interval is always one week;
- relative day deadlines are between 1 and 30;
- fixed deadlines do not precede the final generated occurrence;
- schedule and occurrence ownership.

Optimistic placement and deletion failures restore previous frontend state and show a concise alert. ICS behavior is unchanged.

## Testing

Backend integration tests cover:

- weekday-based first occurrence calculation;
- same-day, N-day, and fixed deadlines;
- individual occurrence exclusion surviving schedule edits;
- whole-series deletion removing moved and edited occurrences;
- original start preservation in placement responses;
- imported events remaining non-deletable.

Frontend tests cover:

- sidebar SVG icons, tooltips, counts, and footer profile;
- drag-state cleanup and original-date display;
- item detail metadata and deadline qualifier;
- view-switch cleanup and instant weekly navigation;
- personal-only context menus across all surfaces;
- recurring weekday form and three deadline modes;
- compact empty copy and weekly header structure;
- shared button styles.

The final gate is the full backend suite, full frontend suite, production build, and desktop browser QA.
