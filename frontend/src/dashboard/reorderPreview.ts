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
