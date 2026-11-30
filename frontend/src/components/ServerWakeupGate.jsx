/* eslint-disable react/prop-types */
import { useCallback, useEffect, useRef, useState } from "react";
import api from "../axios/api";
import ServerWakeupScreen from "./ServerWakeupScreen";
import {
  HEALTH_REQUEST_TIMEOUT_MS,
  createBackendWakeupController,
} from "../utils/startupHealth";

// Poll /api/health through the same-origin proxy before rendering the application.
export default function ServerWakeupGate({ children }) {
  const [status, setStatus] = useState("checking");
  const controllerRef = useRef(null);

  useEffect(() => {
    const controller = createBackendWakeupController({
      probe: (signal) =>
        api.get("/api/health", {
          timeout: HEALTH_REQUEST_TIMEOUT_MS,
          signal,
        }),
      onStatusChange: setStatus,
    });
    controllerRef.current = controller;
    controller.start();

    return () => {
      controller.dispose();
      if (controllerRef.current === controller) {
        controllerRef.current = null;
      }
    };
  }, []);

  const handleRetry = useCallback(() => {
    controllerRef.current?.retry();
  }, []);

  if (status === "ready") {
    return children;
  }

  return <ServerWakeupScreen status={status} onRetry={handleRetry} />;
}
