import { describe, expect, it } from 'vitest';
import { createTodoTransformPreview } from './todoTransformPreview';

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
