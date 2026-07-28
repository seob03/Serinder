export type ReorderPlacement = 'before' | 'after';

export function reorderPreview<T extends { id: string }>(
  current: T[],
  sourceId: string,
  targetId: string,
  placement: ReorderPlacement,
) {
  if (sourceId === targetId) return current;
  const source = current.find((entry) => entry.id === sourceId);
  if (!source) return current;
  const next = current.filter((entry) => entry.id !== sourceId);
  const targetIndex = next.findIndex((entry) => entry.id === targetId);
  if (targetIndex < 0) return current;
  next.splice(targetIndex + (placement === 'after' ? 1 : 0), 0, source);
  return next.every((entry, index) => entry.id === current[index]?.id) ? current : next;
}

export function reorderAtInsertionIndex<T extends { id: string }>(
  current: T[],
  sourceId: string,
  renderedInsertionIndex: number,
) {
  const sourceIndex = current.findIndex((entry) => entry.id === sourceId);
  if (sourceIndex < 0) return current;
  const next = current.filter((entry) => entry.id !== sourceId);
  const insertionIndex = Math.max(0, Math.min(
    next.length,
    renderedInsertionIndex - (sourceIndex < renderedInsertionIndex ? 1 : 0),
  ));
  next.splice(insertionIndex, 0, current[sourceIndex]);
  return next.every((entry, index) => entry.id === current[index]?.id) ? current : next;
}
