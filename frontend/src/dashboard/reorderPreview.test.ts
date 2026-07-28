import { expect, it } from 'vitest';
import { reorderPreview } from './reorderPreview';

const entries = [{ id: 'pink' }, { id: 'yellow' }, { id: 'green' }];

it('preserves the existing array when the requested placement already matches', () => {
  expect(reorderPreview(entries, 'pink', 'yellow', 'before')).toBe(entries);
});

it('returns a reordered array only when the placement changes', () => {
  const reordered = reorderPreview(entries, 'green', 'pink', 'before');
  expect(reordered).not.toBe(entries);
  expect(reordered.map((entry) => entry.id)).toEqual(['green', 'pink', 'yellow']);
});
