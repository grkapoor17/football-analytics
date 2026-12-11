// Activities: the side-effecting steps. Each one runs a single Python task
// (python -m ballon_dor.tasks <cmd>) and turns its exit code into a Temporal
// failure type, so the workflow can react: wait for quota, retry, or stop.

import { execFile } from 'node:child_process';
import path from 'node:path';
import { promisify } from 'node:util';
import { ApplicationFailure } from '@temporalio/activity';

const execFileAsync = promisify(execFile);

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const PYTHON = path.join(REPO_ROOT, '.venv', 'bin', 'python');

// Exit codes from ballon_dor/tasks.py
const EXIT_QUOTA = 75;
const EXIT_RATE = 76;
const EXIT_PLAN = 77;

export interface ApiRequest {
  endpoint: string;
  params: Record<string, string | number>;
}
export interface Plan {
  pending: number;
  requests: ApiRequest[];
}
export interface FetchResult {
  cached: boolean;
  results: number | null;
  remaining: number | null;
}
export interface DqResult {
  passed: boolean;
  checks: string[];
}

interface ExecError extends Error {
  code?: number | string;
  stdout?: string;
  stderr?: string;
}

function lastLine(text: string): string {
  const lines = text.trim().split('\n');
  return lines[lines.length - 1] ?? '';
}

async function runTask<T>(...args: string[]): Promise<T> {
  try {
    const { stdout } = await execFileAsync(PYTHON, ['-m', 'ballon_dor.tasks', ...args], {
      cwd: REPO_ROOT,
      timeout: 5 * 60_000,
      maxBuffer: 20 * 1024 * 1024,
    });
    return JSON.parse(lastLine(stdout)) as T;
  } catch (e) {
    const err = e as ExecError;
    if (typeof err.code !== 'number') throw err; // spawn failure, JSON parse error, ...
    const detail = lastLine(err.stdout ?? '') || lastLine(err.stderr ?? '');
    switch (err.code) {
      case EXIT_QUOTA:
        throw ApplicationFailure.nonRetryable(detail, 'QuotaExhausted');
      case EXIT_PLAN:
        throw ApplicationFailure.nonRetryable(detail, 'PlanRestricted');
      case EXIT_RATE:
        throw ApplicationFailure.retryable(detail, 'RateLimited');
      default:
        throw ApplicationFailure.retryable(
          `task '${args[0]}' exited ${err.code}: ${lastLine(err.stderr ?? '')}`,
          'TaskFailed',
        );
    }
  }
}

/** Requests left in today's API-Football quota. */
export async function getQuota(): Promise<number> {
  const out = await runTask<{ remaining: number }>('quota');
  return out.remaining;
}

/** Requests still missing from the bronze cache, highest priority first. */
export async function planRequests(season: number): Promise<Plan> {
  return runTask<Plan>('plan', String(season));
}

/** Fetch one request into the bronze cache. Idempotent: a cached request costs nothing. */
export async function fetchRequest(req: ApiRequest): Promise<FetchResult> {
  return runTask<FetchResult>('fetch', JSON.stringify(req));
}

/** Rebuild the silver tables from bronze. */
export async function buildSilver(): Promise<string[]> {
  const out = await runTask<{ log: string[] }>('silver');
  return out.log;
}

/** Run the data-quality checks on silver. */
export async function runDataQuality(): Promise<DqResult> {
  return runTask<DqResult>('dq');
}
