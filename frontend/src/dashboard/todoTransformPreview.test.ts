import { describe, expect, it } from 'vitest';
import {
  createTodoInsertionLayout,
  createTodoTransformPreview,
  renderedInsertionAtPointer,
} from './todoTransformPreview';

describe('createTodoTransformPreview', () => {
  it('keeps every card in place for either insertion edge around the source', () => {
    expect(createTodoTransformPreview(5, 1, 1, 80)).toEqual({
      destinationIndex: 1,
      shifts: [0, 0, 0, 0, 0],
    });
    expect(createTodoTransformPreview(5, 1, 2, 80)).toEqual({
      destinationIndex: 1,
      shifts: [0, 0, 0, 0, 0],
    });
  });

  it('closes the source space and opens the destination using only upward transforms', () => {
    expect(createTodoTransformPreview(5, 1, 5, 80)).toEqual({
      destinationIndex: 4,
      shifts: [0, 0, -80, -80, -80],
    });
  });

  it('opens an earlier destination using only downward transforms', () => {
    expect(createTodoTransformPreview(5, 3, 1, 80)).toEqual({
      destinationIndex: 1,
      shifts: [0, 80, 80, 0, 0],
    });
  });
});

describe('createTodoInsertionLayout', () => {
  it('compacts the source row and preserves accurate gaps for mixed card heights', () => {
    expect(createTodoInsertionLayout(
      [0, 60, 160, 260, 340],
      [56, 96, 76, 76, 76],
      2,
    )).toEqual({
      insertionTops: [0, 60, 160, 240, 320],
      sourceDistance: 100,
      sourceHeight: 76,
    });
  });
});

describe('renderedInsertionAtPointer', () => {
  const slotTops = [0, 80, 160, 240, 320];

  it('keeps the insertion guide in the full visual row under the pointer', () => {
    expect(renderedInsertionAtPointer(82, 0, slotTops, 76, 2)).toBe(1);
    expect(renderedInsertionAtPointer(154, 0, slotTops, 76, 2)).toBe(1);
    expect(renderedInsertionAtPointer(166, 0, slotTops, 76, 2)).toBe(3);
    expect(renderedInsertionAtPointer(246, 0, slotTops, 76, 2)).toBe(4);
  });

  it('uses the current list position after scrolling and clamps both ends', () => {
    expect(renderedInsertionAtPointer(482, 400, slotTops, 76, 2)).toBe(1);
    expect(renderedInsertionAtPointer(350, 400, slotTops, 76, 2)).toBe(0);
    expect(renderedInsertionAtPointer(900, 400, slotTops, 76, 2)).toBe(5);
  });
});
