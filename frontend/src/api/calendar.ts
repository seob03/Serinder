import { apiRequest } from './client';

export interface SkippedEvent {
  sequence: number | null;
  summary: string | null;
  reason: string;
}

export interface ImportResult {
  processed: number;
  created: number;
  updated: number;
  archived: number;
  restored: number;
  skipped: number;
  skippedEvents: SkippedEvent[];
}

export interface Course {
  id: string;
  name: string;
  color: string;
}

export interface CalendarItem {
  type: 'IMPORTED_EVENT' | 'PERSONAL_TODO';
  id: string;
  title: string;
  startsAt: string;
  originalStartsAt?: string;
  endsAt: string | null;
  allDay: boolean;
  completed: boolean;
  completedAt: string | null;
  color: string;
  courseId: string | null;
  courseName: string | null;
  important: boolean;
  folderId: string | null;
  folderName: string | null;
  displayOrder: number;
  displayOrderByDate: Record<string, number>;
  scheduledDate?: string | null;
  inLibrary?: boolean;
  userModified?: boolean;
  plannedStartAt?: string | null;
  plannedEndAt?: string | null;
}

export interface TodoInput {
  title: string;
  subject: string | null;
  dueAt: string;
  endsAt: string | null;
  allDay: boolean;
  color: string;
  important: boolean;
  folderId: string | null;
}

export interface TodoFolder {
  id: string;
  name: string;
  collapsed: boolean;
  displayOrder: number;
}

export interface TodoColor {
  id: string;
  label: string;
  color: string;
  displayOrder: number;
}

export interface RecurringScheduleInput {
  baseTitle: string;
  registrationStartDate: string;
  registrationEndDate: string;
  weekday: 'SUNDAY' | 'MONDAY' | 'TUESDAY' | 'WEDNESDAY' | 'THURSDAY' | 'FRIDAY' | 'SATURDAY';
  deadlineMode: 'SAME_DAY' | 'FIXED_DATE' | 'RELATIVE';
  fixedDeadline: string | null;
  relativeAmount: number | null;
  color: string;
  important: boolean;
}

export interface RecurringSchedule extends RecurringScheduleInput {
  id: string;
  occurrences: CalendarItem[];
}

export function uploadCalendar(file: File): Promise<ImportResult> {
  const body = new FormData();
  body.append('file', file);
  return apiRequest<ImportResult>('/api/calendar-imports', { method: 'POST', body });
}

export function getCourses() {
  return apiRequest<Course[]>('/api/courses');
}

export function getCalendarItems(from: Date, to: Date) {
  const query = new URLSearchParams({ from: from.toISOString(), to: to.toISOString() });
  return apiRequest<CalendarItem[]>(`/api/calendar-items?${query}`);
}

export function updateCourseColor(id: string, color: string) {
  return apiRequest<Course>(`/api/courses/${id}`, { method: 'PATCH', body: JSON.stringify({ color }) });
}

export function updateImportedEvent(id: string, patch: {
  completed?: boolean;
  important?: boolean;
}) {
  return apiRequest<CalendarItem>(`/api/events/${id}/state`, { method: 'PATCH', body: JSON.stringify(patch) });
}

export function createTodo(input: TodoInput) {
  return apiRequest<CalendarItem>('/api/todos', { method: 'POST', body: JSON.stringify(input) });
}

export function updateTodo(id: string, patch: Partial<TodoInput> & { completed?: boolean }) {
  return apiRequest<CalendarItem>(`/api/todos/${id}`, { method: 'PATCH', body: JSON.stringify(patch) });
}

export function deleteTodo(id: string) {
  return apiRequest<void>(`/api/todos/${id}`, { method: 'DELETE' });
}

export function getTodoColors() {
  return apiRequest<TodoColor[]>('/api/todo-colors');
}

export function createTodoColor(label: string, color: string) {
  return apiRequest<TodoColor>('/api/todo-colors', {
    method: 'POST', body: JSON.stringify({ label, color }),
  });
}

export function updateTodoColor(id: string, label: string, color: string) {
  return apiRequest<TodoColor>(`/api/todo-colors/${id}`, {
    method: 'PATCH', body: JSON.stringify({ label, color }),
  });
}

export function deleteTodoColor(id: string) {
  return apiRequest<void>(`/api/todo-colors/${id}`, { method: 'DELETE' });
}

export function getTodoFolders() {
  return apiRequest<TodoFolder[]>('/api/todo-folders');
}

export function getTodoLibrary() {
  return apiRequest<CalendarItem[]>('/api/calendar-items/library');
}

export function createLibraryTodo(input: TodoInput) {
  return apiRequest<CalendarItem>('/api/todos/library', {
    method: 'POST', body: JSON.stringify(input),
  });
}

export interface PlacementInput {
  scheduledDate: string | null;
  folderId: string | null;
  displayOrder: number;
}

export function moveCalendarItem(type: CalendarItem['type'], id: string, input: PlacementInput) {
  return apiRequest<CalendarItem>(`/api/calendar-items/${type}/${id}/placement`, {
    method: 'PATCH', body: JSON.stringify(input),
  });
}

export interface ScheduleInput {
  plannedStartAt: string | null;
  plannedEndAt: string | null;
}

export function scheduleCalendarItem(type: CalendarItem['type'], id: string, input: ScheduleInput) {
  return apiRequest<CalendarItem>(`/api/calendar-items/${type}/${id}/schedule`, {
    method: 'PATCH', body: JSON.stringify(input),
  });
}

export function reorderCalendarItems(date: string, items: Array<{
  type: CalendarItem['type']; id: string; displayOrder: number;
}>) {
  return apiRequest<void>('/api/calendar-items/reorder', {
    method: 'POST', body: JSON.stringify({ date, items }),
  });
}

export function reorderLibraryItems(folderId: string | null, items: Array<{
  type: CalendarItem['type']; id: string; displayOrder: number;
}>) {
  return apiRequest<CalendarItem[]>('/api/calendar-items/library/reorder', {
    method: 'POST', body: JSON.stringify({ folderId, items }),
  });
}

export interface CalendarSubscription {
  configured: boolean;
  maskedUrl?: string;
  active?: boolean;
  lastRefreshedAt?: string;
  lastError?: string;
  lastErrorAt?: string;
  created?: number;
  updated?: number;
  archived?: number;
  restored?: number;
  skipped?: number;
}

export function getCalendarSubscription() {
  return apiRequest<CalendarSubscription>('/api/calendar-subscriptions');
}

export function saveCalendarSubscription(url: string) {
  return apiRequest<CalendarSubscription>('/api/calendar-subscriptions', {
    method: 'PUT', body: JSON.stringify({ url }),
  });
}

export function refreshCalendarSubscription() {
  return apiRequest<CalendarSubscription>('/api/calendar-subscriptions/refresh', { method: 'POST' });
}

export function deleteCalendarSubscription() {
  return apiRequest<void>('/api/calendar-subscriptions', { method: 'DELETE' });
}

export function createTodoFolder(name: string) {
  return apiRequest<TodoFolder>('/api/todo-folders', { method: 'POST', body: JSON.stringify({ name }) });
}

export function updateTodoFolder(id: string, patch: { name?: string; collapsed?: boolean }) {
  return apiRequest<TodoFolder>(`/api/todo-folders/${id}`, { method: 'PATCH', body: JSON.stringify(patch) });
}

export function deleteTodoFolder(id: string) {
  return apiRequest<void>(`/api/todo-folders/${id}`, { method: 'DELETE' });
}

export function reorderTodoFolders(folderIds: string[]) {
  return apiRequest<TodoFolder[]>('/api/todo-folders/reorder', {
    method: 'POST', body: JSON.stringify({ folderIds }),
  });
}

export function getRecurringSchedules() {
  return apiRequest<RecurringSchedule[]>('/api/recurring-schedules');
}

export function createRecurringSchedule(input: RecurringScheduleInput) {
  return apiRequest<RecurringSchedule>('/api/recurring-schedules', {
    method: 'POST', body: JSON.stringify(input),
  });
}

export function updateRecurringSchedule(id: string, input: RecurringScheduleInput) {
  return apiRequest<RecurringSchedule>(`/api/recurring-schedules/${id}`, {
    method: 'PATCH', body: JSON.stringify(input),
  });
}

export function deleteRecurringSchedule(id: string) {
  return apiRequest<void>(`/api/recurring-schedules/${id}`, { method: 'DELETE' });
}
