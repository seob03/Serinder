export interface TodoTransformPreview {
  destinationIndex: number;
  shifts: number[];
}

export interface TodoInsertionLayout {
  insertionTops: number[];
  sourceDistance: number;
  sourceHeight: number;
}

export function createTodoInsertionLayout(
  cardTops: number[],
  cardHeights: number[],
  sourceIndex: number,
  fallbackGap = 3,
): TodoInsertionLayout {
  const fallbackHeight = cardHeights.find((height) => height > 0) ?? 68;
  const heights = cardTops.map((_, index) => cardHeights[index] || fallbackHeight);
  const measuredGaps = cardTops.slice(1).map((top, index) => (
    top - cardTops[index] - heights[index]
  )).filter((gap) => gap >= 0);
  const gap = measuredGaps.length > 0 ? Math.min(...measuredGaps) : fallbackGap;
  const sourceIsInList = sourceIndex >= 0 && sourceIndex < cardTops.length;
  const sourceHeight = sourceIsInList ? heights[sourceIndex] : fallbackHeight;
  const nextDistance = sourceIsInList && sourceIndex + 1 < cardTops.length
    ? cardTops[sourceIndex + 1] - cardTops[sourceIndex]
    : 0;
  const sourceDistance = nextDistance > 0 ? nextDistance : sourceHeight + gap;
  const remaining = cardTops.flatMap((top, index) => {
    if (sourceIsInList && index === sourceIndex) return [];
    return [{
      index,
      top: sourceIsInList && index > sourceIndex ? top - sourceDistance : top,
    }];
  });
  if (remaining.length === 0) {
    return {
      insertionTops: [cardTops[0] ?? 0],
      sourceDistance,
      sourceHeight,
    };
  }
  const last = remaining[remaining.length - 1];
  return {
    insertionTops: [
      ...remaining.map((card) => card.top),
      last.top + heights[last.index] + gap,
    ],
    sourceDistance,
    sourceHeight,
  };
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

export function renderedInsertionAtPointer(
  pointerY: number,
  listTop: number,
  slotTops: number[],
  slotHeight: number,
  sourceIndex: number,
): number {
  if (slotTops.length === 0) return 0;
  const localPointerY = pointerY - listTop;
  const centers = slotTops.map((top) => top + slotHeight / 2);
  let destinationIndex = centers.length - 1;
  for (let index = 0; index < centers.length - 1; index += 1) {
    if (localPointerY < (centers[index] + centers[index + 1]) / 2) {
      destinationIndex = index;
      break;
    }
  }
  return sourceIndex >= 0 && destinationIndex >= sourceIndex
    ? destinationIndex + 1
    : destinationIndex;
}
