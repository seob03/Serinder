import '@testing-library/jest-dom/vitest';
import { afterEach } from 'vitest';

afterEach(() => {
  document.querySelectorAll('.todo-drag-preview-host').forEach((preview) => preview.remove());
});
