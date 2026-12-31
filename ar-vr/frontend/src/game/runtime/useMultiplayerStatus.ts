"use client";

import { useEffect, useState } from "react";
import { useGameRuntime } from "./useGameRuntime";
import { useQuery } from "@tanstack/react-query";

export interface MultiplayerSlice {
  gatewayId: string | null;
  connected: boolean;
  playerCount: number;
  myScore: number;
  peers: PeerInfo[];
  sharedStateVersion: number;
}

export interface PeerInfo {
  userId: string;
  displayName: string;
  score: number;
  tier: string;
  lastSeen: number;
}

export function useMultiplayerStatus() {
  const { api } = useGameRuntime();
  const [slice, setSlice] = useState<MultiplayerSlice>({
    gatewayId: null,
    connected: false,
    playerCount: 0,
    myScore: 0,
    peers: [],
    sharedStateVersion: 0,
  });

  const { data, isLoading, isError } = useQuery<
    MultiplayerSlice,
    Error
  >(
    ["multiplayer-status"],
    async () => {
      const response = await api.get("/multiplayer/status");
      return response.data;
    },
    {
      refetchInterval: 3000,
      refetchOnWindowFocus: true,
      staleTime: 1000,
    }
  );

  useEffect(() => {
    if (data) {
      setSlice({
        gatewayId: data.gateway_id,
        connected: data.connected,
        playerCount: data.player_count,
        myScore: data.my_score,
        peers: (data.peers || []).map((p: any) => ({
          userId: p.user_id,
          displayName: p.display_name || `Resident ${String(p.user_id ?? '').slice(0, 6)}`,
          score: p.score,
          tier: p.tier?.key || "new_face",
          lastSeen: p.last_seen || 0,
        })),
        sharedStateVersion: data.shared_state_version || 0,
      });
    }
  }, [data]);

  return {
    ...slice,
    isLoading,
    isError,
  };
}