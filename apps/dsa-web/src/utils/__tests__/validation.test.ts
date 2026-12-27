import { describe, expect, test } from 'vitest';
import {
  isObviouslyInvalidStockQuery,
  looksLikeStockCode,
  validateStockCode,
} from '../validation';

describe('stock code validation', () => {
  test.each([
    ['7203.T', '7203.T'],
    ['6758.t', '6758.T'],
    ['005930.KS', '005930.KS'],
    ['035720.kq', '035720.KQ'],
  ])('accepts JP/KR Yahoo suffix code %s', (input, normalized) => {
    expect(looksLikeStockCode(input)).toBe(true);
    expect(validateStockCode(input)).toEqual({
      valid: true,
      normalized,
    });
    expect(isObviouslyInvalidStockQuery(input)).toBe(false);
  });

  test.each(['7203', '005930.K', '035720.KRX'])(
    'does not treat ambiguous JP/KR-like query %s as a valid suffix code',
    (input) => {
      const result = validateStockCode(input);
      expect(result.valid).toBe(false);
    }
  );

  test.each([
    ['THYAO.IS', 'THYAO.IS'],
    ['asels.is', 'ASELS.IS'],
    ['A1CAP.IS', 'A1CAP.IS'],
    ['XU100.IS', 'XU100.IS'],
  ])('accepts Borsa Istanbul suffix code %s', (input, normalized) => {
    expect(looksLikeStockCode(input)).toBe(true);
    expect(validateStockCode(input)).toEqual({ valid: true, normalized });
  });

  test.each(['1234.IS', 'AB.IS', 'ABCDEFG.IS'])(
    'rejects malformed Borsa Istanbul code %s',
    (input) => {
      expect(validateStockCode(input).valid).toBe(false);
    }
  );

  test.each([
    ['SAP.DE', 'SAP.DE'],
    ['asml.as', 'ASML.AS'],
    ['MC.PA', 'MC.PA'],
    ['azn.l', 'AZN.L'],
    ['NOVO-B.CO', 'NOVO-B.CO'],
    ['nokia.he', 'NOKIA.HE'],
    ['VOLV-B.ST', 'VOLV-B.ST'],
  ])('accepts European Yahoo suffix code %s', (input, normalized) => {
    expect(looksLikeStockCode(input)).toBe(true);
    expect(validateStockCode(input)).toEqual({ valid: true, normalized });
    expect(isObviouslyInvalidStockQuery(input)).toBe(false);
  });

  test.each(['1234.DE', 'A.DE', 'ABCDEFGHIJK.DE', '12.L'])(
    'rejects malformed European code %s',
    (input) => {
      expect(validateStockCode(input).valid).toBe(false);
    }
  );
});
