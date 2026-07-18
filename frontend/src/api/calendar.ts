import { apiRequest } from './client';

export interface SkippedEvent {
  sequence: number | null;
  summary: string | null;
  reason: string;
}

export interface ImportResult {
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
  endsAt: string | null;
  allDay: boolean;
  completed: boolean;
  completedAt: string | null;
  note: string | null;
  color: string;
  courseId: string | null;
  courseName: string | null;
  important: boolean;
  folderId: string | null;
  folderName: string | null;
  displayOrder: number;
}

export interface TodoInput {
  title: string;
  note: string | null;
  dueAt: string;
  endsAt: string | null;
  allDay: boolean;
  color: string;
  important: boolean;
  folderId: string | null;
  displayOrder?: number;
}

export interface TodoFolder {
  id: string;
  name: string;
  collapsed: boolean;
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
  note?: string | null;
  important?: boolean;
  displayOrder?: number;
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

export function getTodoFolders() {
  return apiRequest<TodoFolder[]>('/api/todo-folders');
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
