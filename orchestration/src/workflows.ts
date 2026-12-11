// Workflow: the durable plan for landing one season, spread over as many days
// as the API quota needs. Workflow code must be deterministic (no I/O, no real
// clock); all side effects happen in activities. Temporal records every step,
// so if the worker or laptop dies, the workflow resumes exactly where it was,
// including mid-sleep while waiting for tomorrow's quota.

import {
  ActivityFailure,
  ApplicationFailure,
  continueAsNew,
  defineQuery,
  log,
  proxyActivities,
  setHandler,
  sleep,
} from '@temporalio/workflow';
import type * as activities from './activities';
import { API_TASK_QUEUE } from './shared';

// Pipeline steps: local work, a few retries is plenty.
const { planRequests, buildSilver, runDataQuality } = proxyActivities<typeof activities>({
  startToCloseTimeout: '5 minutes',
  retry: { initialInterval: '5s', backoffCoefficient: 2, maximumAttempts: 3 },
});

// API calls go to the rate-limited queue. Retries back off for transient errors
// (network, per-minute limit); quota and plan errors are non-retryable by type.
const { getQuota, fetchRequest } = proxyActivities<typeof activities>({
  taskQueue: API_TASK_QUEUE,
  startToCloseTimeout: '1 minute',
  // Generous: the rate limiter can hold a task in the queue for a while.
  scheduleToStartTimeout: '30 minutes',
  retry: { initialInterval: '15s', backoffCoefficient: 2, maximumInterval: '2 minutes', maximumAttempts: 6 },
});

export interface IngestInput {
  season: number;
  /** Requests to leave unused each day for ad-hoc checks. */
  reserve?: number;
  /** Carried across continue-as-new runs. */
  fetchedSoFar?: number;
  daysWaited?: number;
}

export interface IngestResult {
  season: number;
  fetched: number;
  daysWaited: number;
  silver: string[];
  dqPassed: boolean;
  dqChecks: string[];
}

export interface IngestProgress {
  phase: 'planning' | 'fetching' | 'waiting_for_quota' | 'building_silver' | 'data_quality' | 'done';
  pending: number;
  fetched: number;
  daysWaited: number;
  resumesAt?: string;
}

export const progressQuery = defineQuery<IngestProgress>('progress');

function isQuotaExhausted(err: unknown): boolean {
  return (
    err instanceof ActivityFailure &&
    err.cause instanceof ApplicationFailure &&
    err.cause.type === 'QuotaExhausted'
  );
}

/** Milliseconds until 00:05 UTC tomorrow, when the daily quota has reset. */
function msUntilQuotaReset(nowMs: number): number {
  const next = new Date(nowMs);
  next.setUTCHours(24, 5, 0, 0);
  return next.getTime() - nowMs;
}

export async function ingestSeasonWorkflow(input: IngestInput): Promise<IngestResult> {
  const reserve = input.reserve ?? 2;
  const progress: IngestProgress = {
    phase: 'planning',
    pending: -1,
    fetched: input.fetchedSoFar ?? 0,
    daysWaited: input.daysWaited ?? 0,
  };
  setHandler(progressQuery, () => progress);

  for (;;) {
    progress.phase = 'planning';
    const plan = await planRequests(input.season);
    progress.pending = plan.pending;
    if (plan.pending === 0) break;

    const quota = await getQuota();
    if (quota <= reserve) {
      // Out of requests for today. Sleep on a durable timer (survives restarts),
      // then start a fresh run so the event history doesn't grow forever.
      const waitMs = msUntilQuotaReset(Date.now()); // Date.now() is replay-safe in workflows
      progress.phase = 'waiting_for_quota';
      progress.resumesAt = new Date(Date.now() + waitMs).toISOString();
      log.info('Daily quota used up; sleeping', { pending: plan.pending, resumesAt: progress.resumesAt });
      await sleep(waitMs);
      return continueAsNew<typeof ingestSeasonWorkflow>({
        ...input,
        fetchedSoFar: progress.fetched,
        daysWaited: progress.daysWaited + 1,
      });
    }

    progress.phase = 'fetching';
    for (const req of plan.requests.slice(0, quota - reserve)) {
      try {
        const res = await fetchRequest(req);
        progress.fetched += 1;
        progress.pending -= 1;
        if (res.remaining !== null && res.remaining <= reserve) break;
      } catch (err) {
        if (isQuotaExhausted(err)) break; // re-plan; the quota check above will sleep
        throw err;
      }
    }
    // Loop: re-plan, because new pages are discovered as page 1s land.
  }

  progress.phase = 'building_silver';
  const silver = await buildSilver();
  progress.phase = 'data_quality';
  const dq = await runDataQuality();
  if (!dq.passed) log.warn('Data-quality checks failed', { checks: dq.checks });
  progress.phase = 'done';

  return {
    season: input.season,
    fetched: progress.fetched,
    daysWaited: progress.daysWaited,
    silver,
    dqPassed: dq.passed,
    dqChecks: dq.checks,
  };
}
