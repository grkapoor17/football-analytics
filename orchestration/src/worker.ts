// Worker: the long-running process that executes workflow and activity code.
// Two workers share one connection:
//   - pipeline queue: runs the workflows and local activities (plan, silver, dq)
//   - api queue: runs only API calls, rate-limited across the whole task queue

import { NativeConnection, Worker } from '@temporalio/worker';
import * as activities from './activities';
import { API_REQUESTS_PER_MINUTE, API_TASK_QUEUE, PIPELINE_TASK_QUEUE } from './shared';

async function run(): Promise<void> {
  const connection = await NativeConnection.connect({
    address: process.env.TEMPORAL_ADDRESS ?? 'localhost:7233',
  });

  const pipeline = await Worker.create({
    connection,
    taskQueue: PIPELINE_TASK_QUEUE,
    workflowsPath: require.resolve('./workflows'),
    activities,
  });

  const api = await Worker.create({
    connection,
    taskQueue: API_TASK_QUEUE,
    activities,
    // Server-side limit for the whole queue, so even several workers can't exceed it.
    maxTaskQueueActivitiesPerSecond: API_REQUESTS_PER_MINUTE / 60,
    maxConcurrentActivityTaskExecutions: 1,
  });

  console.log(`worker up: queues '${PIPELINE_TASK_QUEUE}' and '${API_TASK_QUEUE}'`);
  await Promise.all([pipeline.run(), api.run()]);
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
