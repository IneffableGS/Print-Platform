import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

/**
 * The previous copy of this file imported ../server and ../server/batchEngine.
 * That Node batch server is not part of Print-Platform. The same lifecycle
 * (fail-closed 503, empty scan, idempotency, prefix overlap, cancel, corrupt
 * PDF, scan-failure resume, and compareTaskId linkage) now runs against FastAPI.
 */
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const python = path.join(root, 'backend', '.venv', 'Scripts', 'python.exe');

test('batch lifecycle executes against the FastAPI app', () => {
  const result = spawnSync(
    python,
    ['-m', 'pytest', 'tests/test_batch_lifecycle_closure.py', '-q', '--tb=short'],
    {
      cwd: path.join(root, 'backend'),
      encoding: 'utf8',
      timeout: 180_000,
    }
  );
  const output = `${result.stdout || ''}\n${result.stderr || ''}`;
  assert.equal(result.status, 0, output);
  assert.match(output, /\d+ passed/);
});
