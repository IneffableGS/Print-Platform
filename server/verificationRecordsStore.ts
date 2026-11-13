import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import type {
  VerificationRecord,
  VerificationVerdict,
} from '../src/types/contract.ts';

const DATA_DIR = path.join(process.cwd(), '.data');
const RECORDS_FILE = path.join(DATA_DIR, 'verification-records.json');

let writeLock: Promise<void> = Promise.resolve();

function withWriteLock<T>(fn: () => Promise<T>): Promise<T> {
  const next = writeLock.then(fn, fn);
  writeLock = next.then(
    () => undefined,
    () => undefined
  );
  return next;
}

async function readAllRecordsRaw(): Promise<VerificationRecord[]> {
  try {
    const content = await fs.readFile(RECORDS_FILE, 'utf8');
    const parsed = JSON.parse(content);
    return Array.isArray(parsed) ? (parsed as VerificationRecord[]) : [];
  } catch (err) {
    const code = (err as NodeJS.ErrnoException)?.code;
    if (code === 'ENOENT') return [];
    throw err;
  }
}

async function writeAllRecordsRaw(records: VerificationRecord[]): Promise<void> {
  await fs.mkdir(DATA_DIR, { recursive: true });
  const tmpPath = `${RECORDS_FILE}.${crypto.randomBytes(4).toString('hex')}.tmp`;
  await fs.writeFile(tmpPath, JSON.stringify(records, null, 2), 'utf8');
  await fs.rename(tmpPath, RECORDS_FILE);
}

export async function listVerificationRecords(filter?: {
  verdict?: string;
  q?: string;
}): Promise<VerificationRecord[]> {
  const all = await readAllRecordsRaw();
  const sorted = [...all].sort((a, b) =>
    b.createdAt.localeCompare(a.createdAt)
  );

  return sorted.filter((rec) => {
    if (
      filter?.verdict &&
      filter.verdict !== 'ALL' &&
      rec.verdict !== filter.verdict
    ) {
      return false;
    }
    if (filter?.q && filter.q.trim() !== '') {
      const needle = filter.q.trim().toLowerCase();
      const haystack = [
        rec.id,
        rec.policyNo,
        rec.prtNo,
        rec.productName,
        rec.applicantName,
        rec.xmlFileName,
        rec.oldPdfFileName,
        rec.newPdfFileName,
        rec.reviewer,
        rec.notes,
      ]
        .join(' ')
        .toLowerCase();
      if (!haystack.includes(needle)) return false;
    }
    return true;
  });
}

export async function getVerificationRecordById(
  id: string
): Promise<VerificationRecord | null> {
  const all = await readAllRecordsRaw();
  return all.find((r) => r.id === id) || null;
}

export type CreateVerificationRecordInput = Omit<
  VerificationRecord,
  'id' | 'createdAt' | 'updatedAt'
>;

export async function createVerificationRecord(
  input: CreateVerificationRecordInput
): Promise<VerificationRecord> {
  return withWriteLock(async () => {
    const all = await readAllRecordsRaw();
    const now = new Date();
    const datePart = now.toISOString().slice(0, 10).replace(/-/g, '');
    const suffix = crypto.randomBytes(2).toString('hex').toUpperCase();
    const record: VerificationRecord = {
      ...input,
      id: `VR-${datePart}-${suffix}`,
      createdAt: now.toISOString(),
      updatedAt: now.toISOString(),
    };
    const next = [record, ...all];
    await writeAllRecordsRaw(next);
    return record;
  });
}

export async function updateVerificationRecord(
  id: string,
  patch: Partial<{
    verdict: VerificationVerdict;
    reviewer: string;
    notes: string;
  }>
): Promise<VerificationRecord | null> {
  return withWriteLock(async () => {
    const all = await readAllRecordsRaw();
    const idx = all.findIndex((r) => r.id === id);
    if (idx === -1) return null;
    const updated: VerificationRecord = {
      ...all[idx],
      ...(patch.verdict ? { verdict: patch.verdict } : {}),
      ...(typeof patch.reviewer === 'string' ? { reviewer: patch.reviewer } : {}),
      ...(typeof patch.notes === 'string' ? { notes: patch.notes } : {}),
      updatedAt: new Date().toISOString(),
    };
    all[idx] = updated;
    await writeAllRecordsRaw(all);
    return updated;
  });
}

export async function deleteVerificationRecord(id: string): Promise<boolean> {
  return withWriteLock(async () => {
    const all = await readAllRecordsRaw();
    const next = all.filter((r) => r.id !== id);
    if (next.length === all.length) return false;
    await writeAllRecordsRaw(next);
    return true;
  });
}
