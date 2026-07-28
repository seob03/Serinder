import { expect, it } from 'vitest';
import { reorderAtInsertionIndex, reorderPreview } from './reorderPreview';

const entries = [{ id: 'pink' }, { id: 'yellow' }, { id: 'green' }];

it('preserves the existing array when the requested placement already matches', () => {
  expect(reorderPreview(entries, 'pink', 'yellow', 'before')).toBe(entries);
});

it('returns a reordered array only when the placement changes', () => {
  const reordered = reorderPreview(entries, 'green', 'pink', 'before');
  expect(reordered).not.toBe(entries);
  expect(reordered.map((entry) => entry.id)).toEqual(['green', 'pink', 'yellow']);
});

it('normalizes a rendered insertion slot after removing the dragged entry', () => {
  expect(reorderAtInsertionIndex(entries, 'pink', 3).map((entry) => entry.id))
    .toEqual(['yellow', 'green', 'pink']);
  expect(reorderAtInsertionIndex(entries, 'green', 1).map((entry) => entry.id))
    .toEqual(['pink', 'green', 'yellow']);
});
