import {
  fingerprintOf,
  stableStringify,
} from "../src/middleware/idempotency";

describe("stableStringify", () => {
  describe("deterministic key-sort order", () => {
    test("sorts top-level object keys lexicographically", () => {
      expect(stableStringify({ z: 1, a: 2, m: 3 })).toBe('{"a":2,"m":3,"z":1}');
    });

    test("sorts keys recursively in deeply nested objects", () => {
      const value = {
        z: {
          d: {
            y: true,
            x: false,
          },
          c: 1,
        },
        a: {
          b: {
            k2: "two",
            k1: "one",
          },
          a: 0,
        },
      };

      expect(stableStringify(value)).toBe(
        '{"a":{"a":0,"b":{"k1":"one","k2":"two"}},"z":{"c":1,"d":{"x":false,"y":true}}}',
      );
    });

    test("sorts numeric-like and mixed-case keys by UTF-16 code-unit order", () => {
      const numericKeys = { "10": "ten", "2": "two", "1": "one" };
      expect(stableStringify(numericKeys)).toBe(
        '{"1":"one","10":"ten","2":"two"}',
      );

      const mixedCase = { b: 1, A: 2, a: 3, B: 4 };
      expect(stableStringify(mixedCase)).toBe('{"A":2,"B":4,"a":3,"b":1}');
    });

    test("produces identical output for identical objects with different key insertion orders", () => {
      const first = {
        sellerId: "seller-1",
        quantity: 100,
        metadata: {
          region: "KE",
          vintage: 2024,
          tags: { verified: true, tier: "gold" },
        },
        priceStroops: 5_000_000,
      };

      const second = {
        priceStroops: 5_000_000,
        metadata: {
          tags: { tier: "gold", verified: true },
          vintage: 2024,
          region: "KE",
        },
        sellerId: "seller-1",
        quantity: 100,
      };

      expect(stableStringify(first)).toBe(stableStringify(second));
    });
  });

  describe("array order preservation", () => {
    test("preserves primitive array element order without sorting", () => {
      expect(stableStringify([3, 1, 2])).toBe("[3,1,2]");
      expect(stableStringify(["z", "a", "m"])).toBe('["z","a","m"]');
      expect(stableStringify([1, 2])).not.toBe(stableStringify([2, 1]));
    });

    test("preserves nested array order", () => {
      expect(stableStringify([[3, 2], [1, 0]])).toBe("[[3,2],[1,0]]");
    });

    test("preserves order of arrays of objects while sorting each object's keys", () => {
      const a = [
        { b: 2, a: 1 },
        { d: 4, c: 3 },
      ];
      const b = [
        { a: 1, b: 2 },
        { c: 3, d: 4 },
      ];
      const reordered = [
        { c: 3, d: 4 },
        { a: 1, b: 2 },
      ];

      expect(stableStringify(a)).toBe('[{"a":1,"b":2},{"c":3,"d":4}]');
      expect(stableStringify(a)).toBe(stableStringify(b));
      expect(stableStringify(a)).not.toBe(stableStringify(reordered));
    });

    test("handles objects containing arrays of nested objects deterministically", () => {
      const first = {
        items: [
          { qty: 10, id: "b" },
          { qty: 20, id: "a" },
        ],
        buyerId: "buyer-1",
      };
      const second = {
        buyerId: "buyer-1",
        items: [
          { id: "b", qty: 10 },
          { id: "a", qty: 20 },
        ],
      };

      expect(stableStringify(first)).toBe(stableStringify(second));
      expect(stableStringify(first)).toBe(
        '{"buyerId":"buyer-1","items":[{"id":"b","qty":10},{"id":"a","qty":20}]}',
      );
    });
  });

  describe("Unicode and special character handling", () => {
    test("preserves Unicode strings including accents, CJK, and emojis", () => {
      const payload = {
        emoji: "🌍🚀",
        cjk: "東京",
        accented: "café naïve résumé",
        arabic: "مرحبا",
      };

      expect(stableStringify(payload)).toBe(
        '{"accented":"café naïve résumé","arabic":"مرحبا","cjk":"東京","emoji":"🌍🚀"}',
      );
    });

    test("sorts Unicode object keys deterministically regardless of insertion order", () => {
      const first = { "🚀": 1, "é": 2, "東京": 3, a: 4 };
      const second = { a: 4, "東京": 3, "é": 2, "🚀": 1 };

      expect(stableStringify(first)).toBe(stableStringify(second));
    });

    test("properly escapes special characters in keys and values", () => {
      const value = {
        'quote"key': 'line1\nline2\t"quoted"\\slash',
        "control\u0000key": "a:b,c{d}[e]",
      };

      expect(stableStringify(value)).toBe(
        '{"control\\u0000key":"a:b,c{d}[e]","quote\\"key":"line1\\nline2\\t\\"quoted\\"\\\\slash"}',
      );
    });
  });

  describe("primitives, null, undefined, booleans, numbers, and empty containers", () => {
    test("serializes string primitives", () => {
      expect(stableStringify("")).toBe('""');
      expect(stableStringify("hello")).toBe('"hello"');
      expect(stableStringify("123")).toBe('"123"');
    });

    test("serializes number primitives including edge values", () => {
      expect(stableStringify(0)).toBe("0");
      expect(stableStringify(-0)).toBe("0");
      expect(stableStringify(42)).toBe("42");
      expect(stableStringify(-17.5)).toBe("-17.5");
      expect(stableStringify(1e21)).toBe("1e+21");
      expect(stableStringify(NaN)).toBe("null");
      expect(stableStringify(Infinity)).toBe("null");
      expect(stableStringify(-Infinity)).toBe("null");
    });

    test("serializes booleans and null", () => {
      expect(stableStringify(true)).toBe("true");
      expect(stableStringify(false)).toBe("false");
      expect(stableStringify(null)).toBe("null");
    });

    test("handles top-level and nested undefined deterministically", () => {
      expect(stableStringify(undefined)).toBeUndefined();

      const first = { b: undefined, a: 1 };
      const second = { a: 1, b: undefined };
      expect(stableStringify(first)).toBe(stableStringify(second));
      expect(stableStringify(first)).toBe('{"a":1,"b":undefined}');
    });

    test("serializes empty objects and empty arrays", () => {
      expect(stableStringify({})).toBe("{}");
      expect(stableStringify([])).toBe("[]");
      expect(stableStringify({ b: {}, a: [] })).toBe('{"a":[],"b":{}}');
    });

    test("serializes mixed primitives and null inside objects and arrays", () => {
      const value = {
        flag: false,
        count: 0,
        note: null,
        items: [null, true, false, 0, "", {}, []],
      };

      expect(stableStringify(value)).toBe(
        '{"count":0,"flag":false,"items":[null,true,false,0,"",{},[]],"note":null}',
      );
    });
  });
});

describe("fingerprintOf (idempotency fingerprint stability)", () => {
  const baseReq = {
    method: "POST",
    baseUrl: "/marketplace",
    path: "/listings",
  };

  test("returns a 64-character lowercase hex SHA-256 digest", () => {
    const fp = fingerprintOf({
      ...baseReq,
      body: { sellerId: "seller-1", quantity: 10 },
    });

    expect(fp).toMatch(/^[0-9a-f]{64}$/);
  });

  test("is deterministic across repeated calls with identical input", () => {
    const req = {
      ...baseReq,
      body: {
        sellerId: "seller-1",
        creditBatchId: "batch-2024-KE-001",
        quantity: 100,
        priceStroops: 5_000_000,
      },
    };

    expect(fingerprintOf(req)).toBe(fingerprintOf(req));
  });

  test("produces the exact same fingerprint for identical payloads with different key insertion orders", () => {
    const fp1 = fingerprintOf({
      ...baseReq,
      body: {
        sellerId: "seller-1",
        creditBatchId: "batch-2024-KE-001",
        quantity: 100,
        priceStroops: 5_000_000,
        meta: {
          origin: "Kenya 🌍",
          allocations: [
            { share: 60, recipient: "r1" },
            { share: 40, recipient: "r2" },
          ],
          nested: { z: true, a: null },
        },
      },
    });

    const fp2 = fingerprintOf({
      ...baseReq,
      body: {
        meta: {
          nested: { a: null, z: true },
          allocations: [
            { recipient: "r1", share: 60 },
            { recipient: "r2", share: 40 },
          ],
          origin: "Kenya 🌍",
        },
        priceStroops: 5_000_000,
        quantity: 100,
        creditBatchId: "batch-2024-KE-001",
        sellerId: "seller-1",
      },
    });

    expect(fp1).toBe(fp2);
  });

  test("produces different fingerprints for different payload values", () => {
    const fp1 = fingerprintOf({
      ...baseReq,
      body: { sellerId: "seller-1", quantity: 100 },
    });
    const fp2 = fingerprintOf({
      ...baseReq,
      body: { sellerId: "seller-1", quantity: 101 },
    });

    expect(fp1).not.toBe(fp2);
  });

  test("produces different fingerprints when keys are added or omitted", () => {
    const fp1 = fingerprintOf({
      ...baseReq,
      body: { sellerId: "seller-1", quantity: 100 },
    });
    const fp2 = fingerprintOf({
      ...baseReq,
      body: { sellerId: "seller-1", quantity: 100, note: "" },
    });

    expect(fp1).not.toBe(fp2);
  });

  test("produces different fingerprints when value types differ", () => {
    const fpNumber = fingerprintOf({
      ...baseReq,
      body: { quantity: 100 },
    });
    const fpString = fingerprintOf({
      ...baseReq,
      body: { quantity: "100" },
    });
    const fpNull = fingerprintOf({
      ...baseReq,
      body: { quantity: null },
    });
    const fpBool = fingerprintOf({
      ...baseReq,
      body: { quantity: false },
    });

    expect(new Set([fpNumber, fpString, fpNull, fpBool]).size).toBe(4);
  });

  test("produces different fingerprints when array element order changes", () => {
    const fp1 = fingerprintOf({
      ...baseReq,
      body: { items: [{ id: "a" }, { id: "b" }] },
    });
    const fp2 = fingerprintOf({
      ...baseReq,
      body: { items: [{ id: "b" }, { id: "a" }] },
    });

    expect(fp1).not.toBe(fp2);
  });

  test("produces different fingerprints for different HTTP methods or paths", () => {
    const body = { quantity: 10 };

    const postListings = fingerprintOf({
      method: "POST",
      baseUrl: "/marketplace",
      path: "/listings",
      body,
    });
    const putListings = fingerprintOf({
      method: "PUT",
      baseUrl: "/marketplace",
      path: "/listings",
      body,
    });
    const postPurchases = fingerprintOf({
      method: "POST",
      baseUrl: "/marketplace",
      path: "/purchases",
      body,
    });
    const postCredits = fingerprintOf({
      method: "POST",
      baseUrl: "/credits",
      path: "/retire",
      body,
    });

    expect(
      new Set([postListings, putListings, postPurchases, postCredits]).size,
    ).toBe(4);
  });

  test("treats undefined or null request body equivalently to an empty object", () => {
    const fpEmpty = fingerprintOf({ ...baseReq, body: {} });
    const fpUndefined = fingerprintOf({ ...baseReq, body: undefined });
    const fpNull = fingerprintOf({ ...baseReq, body: null });

    expect(fpUndefined).toBe(fpEmpty);
    expect(fpNull).toBe(fpEmpty);
  });
});
