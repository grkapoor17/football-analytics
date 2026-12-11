// Client: starts workflows and asks them how they're doing.
//   npm run ingest -- 2024    start (or attach to) the 2024-25 ingest
//   npm run status -- 2024    live progress from the running workflow

import { Client, Connection, WorkflowIdConflictPolicy } from '@temporalio/client';
import { ingestSeasonWorkflow, progressQuery } from './workflows';
import { PIPELINE_TASK_QUEUE, ingestWorkflowId } from './shared';

async function main(): Promise<void> {
  const [cmd = 'status', seasonArg = '2024'] = process.argv.slice(2);
  const season = Number(seasonArg);
  const connection = await Connection.connect({ address: process.env.TEMPORAL_ADDRESS ?? 'localhost:7233' });
  const client = new Client({ connection });
  const workflowId = ingestWorkflowId(season);

  if (cmd === 'ingest') {
    // One workflow per season. Starting it twice attaches to the running one
    // instead of creating a duplicate.
    const handle = await client.workflow.start(ingestSeasonWorkflow, {
      taskQueue: PIPELINE_TASK_QUEUE,
      workflowId,
      args: [{ season }],
      workflowIdConflictPolicy: WorkflowIdConflictPolicy.USE_EXISTING,
    });
    console.log(`started ${workflowId} (run ${handle.firstExecutionRunId})`);
    console.log('watch it at http://localhost:8233');
  } else if (cmd === 'status') {
    const handle = client.workflow.getHandle(workflowId);
    const desc = await handle.describe();
    console.log(`${workflowId}: ${desc.status.name}`);
    if (desc.status.name === 'RUNNING') {
      console.log(await handle.query(progressQuery));
    } else if (desc.status.name === 'COMPLETED') {
      console.log(JSON.stringify(await handle.result(), null, 2));
    }
  } else {
    throw new Error(`unknown command '${cmd}' (use ingest | status)`);
  }
  await connection.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
