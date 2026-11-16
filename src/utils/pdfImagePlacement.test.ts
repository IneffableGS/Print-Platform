import test from 'node:test';
import assert from 'node:assert/strict';
import {
  collectPlacedImages,
  refineSquareMark,
} from './pdfImagePlacement.ts';

const ops = {
  save: 1,
  restore: 2,
  transform: 3,
  paintImageXObject: 4,
  paintInlineImageXObject: 5,
  paintImageMaskXObject: 6,
};

test('full-page backgrounds, dots, and duplicate seals are not content images', () => {
  const images = collectPlacedImages(
    [1, 3, 4, 2, 1, 3, 4, 2, 1, 3, 4, 2, 1, 3, 4, 2],
    [
      null,
      [700, 0, 0, 500, 0, 0],
      null,
      null,
      null,
      [3, 0, 0, 3, 12, 12],
      null,
      null,
      null,
      [100, 0, 0, 100, 80, 400],
      null,
      null,
      null,
      [100, 0, 0, 100, 81, 401],
      null,
      null,
    ],
    ops,
    709,
    499
  );
  assert.equal(images.length, 1);
  assert.equal(images[0].kind, 'qr');
  const refined = refineSquareMark(images[0], null, false);
  assert.equal(refined.kind, 'seal');
});

test('a decoded square mark stays a QR code and keeps the payload', () => {
  const refined = refineSquareMark(
    { x: 40, y: 400, w: 56, h: 56, kind: 'qr' },
    'https://example.test/policy',
    false
  );
  assert.equal(refined.kind, 'qr');
  assert.equal(refined.text, 'https://example.test/policy');
});

test('an annotation seal keeps the annotation position and is not duplicated', () => {
  const images = collectPlacedImages(
    [7, 3, 4, 8, 7, 3, 4, 8],
    [
      ['seal', [169, 70, 269, 170], [1, 0, 0, 1, 169, 70], [1, 0, 0, 1, 0, 0], false],
      [100, 0, 0, 100, 0, 0],
      null,
      null,
      ['seal-2', [169, 70, 269, 170], [1, 0, 0, 1, 169, 70], [1, 0, 0, 1, 0, 0], false],
      [100, 0, 0, 100, 0, 0],
      null,
      null,
    ],
    { ...ops, beginAnnotation: 7, endAnnotation: 8 },
    729,
    516
  );
  assert.equal(images.length, 1);
  assert.ok(Math.abs(images[0].x - 169) < 1);
  assert.ok(Math.abs(images[0].y - 70) < 1);
  assert.equal(refineSquareMark(images[0], null, true).kind, 'seal');
});

test('a zero-height fake image is dropped', () => {
  const images = collectPlacedImages(
    [3, 4],
    [[80, 0, 0, 0.2, 10, 10], null],
    ops,
    709,
    499
  );
  assert.equal(images.length, 0);
});
