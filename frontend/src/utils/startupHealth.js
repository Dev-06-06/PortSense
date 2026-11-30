export const HEALTH_POLL_INTERVAL_MS = 4000;
export const HEALTH_REQUEST_TIMEOUT_MS = 5000;
export const HEALTH_GRACE_PERIOD_MS = 1200;
export const HEALTH_MAX_WAIT_MS = 120000;

export function isHealthyResponse(response) {
  return Boolean(
    response &&
      response.status === 200 &&
      response.data &&
      response.data.status === "ok"
  );
}

/**
 * Coordinate initial backend health checking, bounded wake-up polling,
 * timeout handling, retry restarts, and teardown cleanup.
 */
export function createBackendWakeupController({
  probe,
  onStatusChange,
  now = () => Date.now(),
  setTimeoutFn = (fn, delay) => globalThis.setTimeout(fn, delay),
  clearTimeoutFn = (id) => globalThis.clearTimeout(id),
  createAbortController = () =>
    typeof AbortController !== "undefined" ? new AbortController() : null,
  graceMs = HEALTH_GRACE_PERIOD_MS,
  pollIntervalMs = HEALTH_POLL_INTERVAL_MS,
  maxWaitMs = HEALTH_MAX_WAIT_MS,
}) {
  let status = "checking";
  let disposed = false;
  let settled = false;
  let currentRunId = 0;
  let deadline = 0;
  let graceTimer = null;
  let pollTimer = null;
  let deadlineTimer = null;
  let activeController = null;

  const setStatus = (nextStatus) => {
    if (status === nextStatus) {
      return;
    }
    status = nextStatus;
    onStatusChange(nextStatus);
  };

  const clearGraceTimer = () => {
    if (graceTimer !== null) {
      clearTimeoutFn(graceTimer);
      graceTimer = null;
    }
  };

  const clearPollTimer = () => {
    if (pollTimer !== null) {
      clearTimeoutFn(pollTimer);
      pollTimer = null;
    }
  };

  const clearDeadlineTimer = () => {
    if (deadlineTimer !== null) {
      clearTimeoutFn(deadlineTimer);
      deadlineTimer = null;
    }
  };

  const clearAllTimers = () => {
    clearGraceTimer();
    clearPollTimer();
    clearDeadlineTimer();
  };

  const abortActiveProbe = () => {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
  };

  const handleTimeout = (runId) => {
    if (disposed || settled || runId !== currentRunId) {
      return;
    }
    currentRunId += 1;
    clearAllTimers();
    abortActiveProbe();
    setStatus("timeout");
  };

  const runAttempt = async (runId) => {
    if (disposed || settled || runId !== currentRunId) {
      return;
    }

    if (now() >= deadline) {
      handleTimeout(runId);
      return;
    }

    const controller = createAbortController();
    activeController = controller;

    let response = null;
    try {
      response = await probe(controller ? controller.signal : undefined);
    } catch {
      response = null;
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }

    if (disposed || settled || runId !== currentRunId) {
      return;
    }

    if (isHealthyResponse(response)) {
      settled = true;
      currentRunId += 1;
      clearAllTimers();
      setStatus("ready");
      return;
    }

    clearGraceTimer();

    const remainingMs = deadline - now();
    if (remainingMs <= 0) {
      handleTimeout(runId);
      return;
    }

    setStatus("waking");
    pollTimer = setTimeoutFn(
      () => runAttempt(runId),
      Math.min(pollIntervalMs, remainingMs)
    );
  };

  const beginRun = (initialStatus) => {
    if (disposed || settled) {
      return;
    }
    currentRunId += 1;
    const runId = currentRunId;

    clearAllTimers();
    abortActiveProbe();

    deadline = now() + maxWaitMs;
    setStatus(initialStatus);

    if (initialStatus === "checking") {
      graceTimer = setTimeoutFn(() => {
        graceTimer = null;
        if (!disposed && !settled && runId === currentRunId && status === "checking") {
          setStatus("waking");
        }
      }, graceMs);
    }

    deadlineTimer = setTimeoutFn(() => {
      deadlineTimer = null;
      handleTimeout(runId);
    }, maxWaitMs);

    runAttempt(runId);
  };

  return {
    start() {
      beginRun("checking");
    },
    retry() {
      if (disposed || settled) {
        return;
      }
      beginRun("waking");
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      currentRunId += 1;
      clearAllTimers();
      abortActiveProbe();
    },
  };
}
