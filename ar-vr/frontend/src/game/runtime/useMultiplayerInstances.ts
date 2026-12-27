"use client";

import { useEffect, useState } from "react";
import { useGameRuntime } from "./useGameRuntime";
import { useQuery } from "@tanstack/react-query";

export interface MultiplayerInstance {
  id: string;
  kind: string;
  status: string;
  ownerId: string | null;
  capacity: number;
  population: number;
  available: number;
  gatewayId: string | null;
  leaseExpires: number | null;
  leaseExpired: boolean;
  stateVersion: number;
  createdAt: number;
}

export interface MultiplayerInstancesSlice {
  instances: MultiplayerInstance[];
  destinationId: string;
  isLoading: boolean;
  error: string | null;
}

export function useMultiplayerInstances(destinationId: string) {
  const { api } = useGameRuntime();
  const [slice, setSlice] = useState<MultiplayerInstancesSlice>({
    instances: [],
    destinationId,
    isLoading: true,
    error: null,
  });

  const { data, isLoading: queryIsLoading, isError, refetch } = useQuery<
    { destination_id: string; instances: MultiplayerInstance[]; total_capacity: number; total_population: number; server_time: number },
    Error
  >(
    ["multiplayer-instances", destinationId],
    async () => {
      const response = await api.get(`/world/multiplayer/instances/${destinationId}`);
      return response.data;
    },
    {
      enabled: !!destinationId,
      refetchInterval: 15000,
      refetchOnWindowFocus: true,
      staleTime: 10000,
    }
  );

  useEffect(() => {
    if (data) {
      setSlice({
        instances: data.instances,
        destinationId: data.destination_id,
        isLoading: false,
        error: null,
      });
    } else if (isError) {
      setSlice({
        instances: [],
        destinationId,
        isLoading: false,
        error: "Failed to load instances",
      });
    }
  }, [data, isError]);

  return {
    ...slice,
    isLoading: slice.isLoading || queryIsLoading,
    refetch,
  };
}