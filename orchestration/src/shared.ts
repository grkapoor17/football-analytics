// Constants shared by the worker, the client and the workflow code.
// Kept free of Node imports so the workflow sandbox can import it.

/** Pipeline work that doesn't touch the API: planning, silver build, data quality. */
export const PIPELINE_TASK_QUEUE = 'football-pipeline';

/**
 * Anything that calls API-Football. A separate queue so one worker can enforce the
 * API's per-minute limit for every caller, no matter how many workflows are running.
 */
export const API_TASK_QUEUE = 'api-football';

/** Free plan: 10 requests/minute. Stay just under it. */
export const API_REQUESTS_PER_MINUTE = 9;

export const ingestWorkflowId = (season: number) => `ingest-season-${season}`;
