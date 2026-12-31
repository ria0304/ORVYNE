"use client";

import { useMultiplayerReconnect } from "../runtime/useMultiplayerReconnect";
import { use } from "react";
import { HStack, VStack, Text, Badge, Spinner, ProgressBar } from "@designkit/react";

export function MultiplayerReconnectPanel() {
  const {
    reconnecting,
    resumed,
    sessionExpired,
    serverTime,
    expiresAt,
    graceSeconds,
    needsResync,
    myScore,
    myTier,
    peerCount,
    peers,
    isLoading,
  } = useMultiplayerReconnect();

  if (isLoading) {
    return null;
  }

  if (sessionExpired) {
    return (
      <VStack width="full" spacing={4} padding={8} borderRadius={8} bg="error">
        <Text fontSize={16} fontWeight={600} color="error">
          Session Expired
        </Text>
        <Text fontSize={12} color="muted">
          Your session has expired. Please reconnect or return to the title screen.
        </Text>
        <Button onClick={() => window.location.reload()} size="small" marginTop={4}>
          Reload
        </Button>
      </VStack>
    );
  }

  if (reconnecting) {
    return (
      <VStack width="full" spacing={4} padding={8} borderRadius={8} bg="surface">
        <Text fontSize={16} fontWeight={600}>
          Reconnecting...
        </Text>
        <ProgressBar value={Math.min(((Date.now() / 1000) % 60) / 60 * 100, 100)} />
        <Text fontSize={12} color="muted">
          Grace period: {graceSeconds}s remaining
        </Text>
      </VStack>
    );
  }

  return (
    <VStack width="full" spacing={4} padding={8} borderRadius={8} bg="surface">
      <HStack justify="between" align="center" spacing={2}>
        <Text fontSize={14} fontWeight={500}>
          Multiplayer Session
        </Text>
        <Badge status={resumed ? "success" : "online"} />
      </HStack>

      <HStack justify="between" spacing={2}>
        <Text>Score: {myScore}</Text>
        <Text fontSize={10} color="muted">
          Tier: {myTier}
        </Text>
      </HStack>

      <HStack justify="between" spacing={2}>
        <Text fontSize={11} color="muted">
          Peers: {peerCount}
        </Text>
        <Text fontSize={11} color="muted">
          Server time: {Math.round(serverTime)}s ago
        </Text>
      </HStack>

      {needsResync && (
        <VStack spacing={2}>
          <Text fontSize={11} color="warning">
            Connection state out of sync. Resyncing...
          </Text>
          <Button onClick={() => {}} size="small" disabled>
            Resync State
          </Button>
        </VStack>
      )}

      <Spacer height={4} />
      <Text fontSize={10} color="muted">
        {peers.length} peer(s) online
      </Text>

      <Spacer height={8} />
    </VStack>
  );
}