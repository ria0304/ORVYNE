"use client";

import { useMultiplayerStatus } from "../runtime/useMultiplayerStatus";
import { use } from "react";
import { HStack, VStack, Text, Badge, ProgressBar, Spacer } from "@designkit/react";

export function MultiplayerStatusPanel() {
  const {
    gatewayId,
    connected,
    playerCount,
    myScore,
    peers,
    sharedStateVersion,
    isLoading,
  } = useMultiplayerStatus();

  if (isLoading) {
    return null;
  }

  const tierFor = (score: number) => {
    const tiers = [
      { key: "new_face", name: "New face", min_score: 0 },
      { key: "acquaintance", name: "Acquaintance", min_score: 5 },
      { key: "neighbour", name: "Neighbour", min_score: 15 },
      { key: "confidant", name: "Confidant", min_score: 30 },
      { key: "kindred", name: "Kindred", min_score: 55 },
    ];
    let current = tiers[0];
    for (const tier of tiers) {
      if (score >= tier.min_score) {
        current = tier;
      } else {
        break;
      }
    }
    return current;
  };

  const myTier = tierFor(myScore);

  return connected ? (
    <VStack width="full" spacing={4} padding={8} borderRadius={8} bg="surface">
      <HStack justify="between" align="center" spacing={2}>
        <Text fontSize={16} fontWeight={600}>
          Multiplayer Session
        </Text>
        <Badge status={connected ? "online" : "offline"} />
      </HStack>

      <HStack justify="between" spacing={2}>
        <Text>Players: {playerCount}</Text>
        <Text>Version: {sharedStateVersion}</Text>
      </HStack>

      <Hstack justify="between" spacing={2}>
        <Text fontSize={12} color="muted">
          My Score: {myScore}
        </Text>
        <Text fontSize={12} color="muted">
          Tier: {myTier.name}
        </Text>
      </Hstack>

      <Spacer height={4} />

      <Text fontSize={11} color="muted">
        Peers:
      </Text>
      {peers.map((peer) => (
        <HStack justify="between" spacing={2} key={peer.userId} fontSize={10} color="muted">
          <Text>{peer.displayName}</Text>
          <Text>{peer.tier}</Text>
        </Hstack>
      ))}

      <Spacer height={8} />
    </VStack>
  ) : (
    <Text fontSize={12} color="muted" style={{ textAlign: "center" }}>
      Not connected to multiplayer session
    </Text>
  );
}