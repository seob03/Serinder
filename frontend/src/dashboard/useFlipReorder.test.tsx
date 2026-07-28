import { render } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { useFlipReorder } from './useFlipReorder';

function ReorderHarness({ keys }: { keys: string[] }) {
  const ref = useFlipReorder<HTMLDivElement>(keys.join('|'));
  return <div ref={ref}>
    {keys.map((key) => <span key={key} data-flip-key={key}>{key}</span>)}
  </div>;
}

it('animates children from their previous position after a live reorder', () => {
  const animate = vi.fn(() => ({ cancel: vi.fn() }));
  const originalAnimate = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'animate');
  const originalBounds = HTMLElement.prototype.getBoundingClientRect;
  Object.defineProperty(HTMLElement.prototype, 'animate', {
    configurable: true,
    value: animate,
  });
  HTMLElement.prototype.getBoundingClientRect = function getBoundingClientRect() {
    const index = this.parentElement ? [...this.parentElement.children].indexOf(this) : 0;
    const left = index * 40;
    return {
      x: left, y: 0, left, top: 0, right: left + 30, bottom: 30,
      width: 30, height: 30, toJSON: () => ({}),
    };
  };

  try {
    const { rerender } = render(<ReorderHarness keys={['first', 'second']} />);
    rerender(<ReorderHarness keys={['second', 'first']} />);

    expect(animate).toHaveBeenCalledWith([
      { transform: 'translate(40px, 0px)' },
      { transform: 'translate(0, 0)' },
    ], {
      duration: 170,
      easing: 'cubic-bezier(.2,.8,.2,1)',
    });
  } finally {
    HTMLElement.prototype.getBoundingClientRect = originalBounds;
    if (originalAnimate) Object.defineProperty(HTMLElement.prototype, 'animate', originalAnimate);
    else delete (HTMLElement.prototype as { animate?: unknown }).animate;
  }
});

it('cancels the previous movement before retargeting a rapid reorder', () => {
  const animations: Array<{ cancel: ReturnType<typeof vi.fn> }> = [];
  const originalAnimate = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'animate');
  const originalBounds = HTMLElement.prototype.getBoundingClientRect;
  Object.defineProperty(HTMLElement.prototype, 'animate', {
    configurable: true,
    value: vi.fn(() => {
      const animation = { cancel: vi.fn() };
      animations.push(animation);
      return animation;
    }),
  });
  HTMLElement.prototype.getBoundingClientRect = function getBoundingClientRect() {
    const index = this.parentElement ? [...this.parentElement.children].indexOf(this) : 0;
    const left = index * 40;
    return {
      x: left, y: 0, left, top: 0, right: left + 30, bottom: 30,
      width: 30, height: 30, toJSON: () => ({}),
    };
  };

  try {
    const { rerender } = render(<ReorderHarness keys={['first', 'second']} />);
    rerender(<ReorderHarness keys={['second', 'first']} />);
    expect(animations).toHaveLength(2);

    rerender(<ReorderHarness keys={['first', 'second']} />);
    expect(animations[0].cancel).toHaveBeenCalledOnce();
    expect(animations[1].cancel).toHaveBeenCalledOnce();
  } finally {
    HTMLElement.prototype.getBoundingClientRect = originalBounds;
    if (originalAnimate) Object.defineProperty(HTMLElement.prototype, 'animate', originalAnimate);
    else delete (HTMLElement.prototype as { animate?: unknown }).animate;
  }
});
