import { describe, expect, it } from 'vitest';
import { runAllSelfTests } from './selfTests';

describe('Community Finance calculation engine self-tests', () => {
  const results = runAllSelfTests();

  for (const res of results) {
    it(res.name, () => {
      expect(res.passed, res.detail).toBe(true);
    });
  }
});
