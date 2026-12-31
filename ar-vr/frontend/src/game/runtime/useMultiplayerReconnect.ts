"use client";

import { useEffect, useState } from "react";
import { useGameRuntime } from "./useGameRuntime";
import { useQuery } from "@tanstack/react-query";

export interface MultiplayerReconnectState {
  reconnecting: boolean;
  resumed: boolean;
  sessionExpired: boolean;
  serverTime: number;
  expiresAt: number;
  graceSeconds: number;
  needsResync: boolean;
  myScore: number;
  myTier: string;
  peerCount: number;
  peers: PeerInfo[];
}

export interface PeerInfo {
  userId: string;
  displayName: string;
  score: number;
  tier: string;
  status: "online" | "away" | "offline";
}

export function useMultiplayerReconnect() {
  const { api } = useGameRuntime();
  const [state, setState] = useState<MultiplayerReconnectState>({
    reconnecting: false,
    resumed: false,
    sessionExpired: false,
    serverTime: 0,
    expiresAt: 0,
    graceSeconds: 300,
    needsResync: false,
    myScore: 0,
    myTier: "new_face",
    peerCount: 0,
    peers: [],
  });

  const { data, isLoading, isError, refetch } = useQuery<
    MultiplayerReconnectState,
    Error
  >(
    ["multiplayer-reconnect"],
    async () => {
      const response = await api.get("/multiplayer/reconnect-status");
      return response.data;
    },
    {
      refetchInterval: 2000,
      refetchOnWindowFocus: true,
      staleTime: 500,
    }
  );

  useEffect(() => {
    if (data) {
      const { reconnecting, resumed, sessionExpired, ...rest } = data;
      setState({
        reconnecting,
        resumed,
        sessionExpired,
        serverTime: rest.server_time || 0,
        expiresAt: rest.expires_at || 0,
        graceSeconds: rest.grace_seconds || 300,
        needsResync: rest.needs_resync || false,
        myScore: rest.my_score || 0,
        myTier: rest.my_tier || "new_face",
        peerCount: rest.peer_count || 0,
        peers: (rest.peers || []).map((p: any) => ({
          userId: p.user_id,
          displayName: p.display_name || `Resident ${String(p.user_id ?? '').slice(0, 6)}`,
          score: p.score,
          tier: p.tier?.key || "new_face",
          status: p.status || "online",
        })),
      });
    }
  }, [data]);

  return {
    ...state,
    isLoading,
    isError,
    refresh: () => setState((s) => ({ ...s, reconnecting: true })),
    resync: () => refetch(),
  };
}