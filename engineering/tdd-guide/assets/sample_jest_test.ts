import { describe, it, expect } from '@jest/globals';
import { applyDiscount } from '../src/discount';

describe('applyDiscount', () => {
  it('applies 10% off orders over 100', () => {
    expect(applyDiscount(200, 'SAVE10')).toBe(180);
  });

  it("rejects an expired coupon", () => {
    expect(() => applyDiscount(50, 'OLD')).toThrow('expired');
  });

  test('never returns a negative total', () => {
    expect(applyDiscount(5, 'BIG')).toBeGreaterThanOrEqual(0);
  });
});
