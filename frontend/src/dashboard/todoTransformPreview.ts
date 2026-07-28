export interface TodoTransformPreview {
  destinationIndex: number;
  shifts: number[];
}

export function createTodoTransformPreview(
  count: number,
  sourceIndex: number,
  renderedInsertionIndex: number,
  distance: number,
): TodoTransformPreview {
  const insertionIndex = Math.max(0, Math.min(count, renderedInsertionIndex));
  const destinationIndex = Math.max(
    0,
    Math.min(count - 1, insertionIndex > sourceIndex ? insertionIndex - 1 : insertionIndex),
  );
  const shifts = Array.from({ length: count }, (_, index) => {
    if (destinationIndex > sourceIndex && index > sourceIndex && index <= destinationIndex) {
      return -distance;
    }
    if (destinationIndex < sourceIndex && index >= destinationIndex && index < sourceIndex) {
      return distance;
    }
    return 0;
  });
  return { destinationIndex, shifts };
}
