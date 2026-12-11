// Workflow tests with Temporal's time-skipping test server: a workflow that
// sleeps until tomorrow's quota reset finishes in about a second, using fake
// activities, so the real API is never called.

import assert from 'node:assert/strict';
import { ApplicationFailure } from '@temporalio/activity';
import { TestWorkflowEnvironment } from '@temporalio/testing';
import { Worker } from '@temporalio/worker';
import type { ApiRequest, DqResult, FetchResult, Plan } from './activities';
import { API_TASK_QUEUE, PIPELINE_TASK_QUEUE } from './shared';
import { ingestSeasonWorkflow } from './workflows';

/**
 * Fake API with a tiny daily quota. The workflow only re-checks quota after a
 * low reading once it has slept, so the second low reading means "a new day".
 */
function fakeActivities(opts: { pending: number; quota: number; reserve?: number }) {
  const reserve = opts.reserve ?? 0;
  const state = {
    pending: Array.from({ length: opts.pending }, (_, i): ApiRequest => ({
      endpoint: 'players',
      params: { team: i + 1, season: 2024, page: 1 },
    })),
    quota: opts.quota,
    sawLowQuota: false,
    fetchCalls: 0,
    silverCalls: 0,
  };
  const activities = {
    async getQuota(): Promise<number> {
      if (state.quota <= reserve && state.sawLowQuota) state.quota = 100; // a new day
      if (state.quota <= reserve) state.sawLowQuota = true;
      return state.quota;
    },
    async planRequests(): Promise<Plan> {
      return { pending: state.pending.length, requests: [...state.pending] };
    },
    async fetchRequest(req: ApiRequest): Promise<FetchResult> {
      state.fetchCalls += 1;
      if (state.quota === 0) throw ApplicationFailure.nonRetryable('limit reached', 'QuotaExhausted');
      state.quota -= 1;
      state.pending = state.pending.filter((r) => r.params.team !== req.params.team);
      return { cached: false, results: 20, remaining: state.quota };
    },
    async buildSilver(): Promise<string[]> {
      state.silverCalls += 1;
      return ['silver.fixtures 1 rows'];
    },
    async runDataQuality(): Promise<DqResult> {
      return { passed: true, checks: ['[PASS] fake'] };
    },
  };
  return { state, activities };
}

describe('ingestSeasonWorkflow', function () {
  this.timeout(60_000);
  let env: TestWorkflowEnvironment;

  before(async () => {
    env = await TestWorkflowEnvironment.createTimeSkipping();
  });
  after(async () => {
    await env?.teardown();
  });

  async function runWith(fake: ReturnType<typeof fakeActivities>, reserve = 0) {
    const mk = (taskQueue: string, withWorkflows: boolean) =>
      Worker.create({
        connection: env.nativeConnection,
        taskQueue,
        activities: fake.activities,
        ...(withWorkflows ? { workflowsPath: require.resolve('./workflows') } : {}),
      });
    const pipeline = await mk(PIPELINE_TASK_QUEUE, true);
    const api = await mk(API_TASK_QUEUE, false);
    return pipeline.runUntil(
      api.runUntil(
        env.client.workflow.execute(ingestSeasonWorkflow, {
          taskQueue: PIPELINE_TASK_QUEUE,
          workflowId: `test-${Math.random().toString(36).slice(2)}`,
          args: [{ season: 2024, reserve }],
        }),
      ),
    );
  }

  it('finishes in one day when the quota is enough', async () => {
    const fake = fakeActivities({ pending: 3, quota: 10 });
    const result = await runWith(fake);
    assert.equal(result.fetched, 3);
    assert.equal(result.daysWaited, 0);
    assert.equal(fake.state.silverCalls, 1);
  });

  it('sleeps until the quota resets, then resumes and finishes', async () => {
    const fake = fakeActivities({ pending: 5, quota: 2 });
    const result = await runWith(fake);
    assert.equal(result.fetched, 5, 'every request fetched across both days');
    assert.equal(result.daysWaited, 1, 'waited for exactly one quota reset');
    assert.equal(fake.state.fetchCalls, 5, 'no wasted calls while out of quota');
    assert.equal(fake.state.silverCalls, 1, 'silver built once, at the end');
  });

  it('keeps the reserve unused', async () => {
    const fake = fakeActivities({ pending: 3, quota: 4, reserve: 2 });
    const result = await runWith(fake, 2);
    // 2 usable requests on day 1, then a wait, then the last one on day 2
    assert.equal(result.fetched, 3);
    assert.equal(result.daysWaited, 1);
    assert.equal(fake.state.fetchCalls, 3, 'never dipped into the reserve');
  });
});
