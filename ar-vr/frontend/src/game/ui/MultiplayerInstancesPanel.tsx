"use client";

import { useMultiplayerInstances } from "../runtime/useMultiplayerInstances";
import { use } from "react";
import { HStack, VStack, Text, Badge, Progress, Spinner } from "@designkit/react";

export function MultiplayerInstancesPanel() {
  const { destinationId, instances, isLoading, error, refetch } = useMultiplayerInstances("orvyne-lane");

  if (isLoading) {
    return <Spinner size="xl" />
  }

  if (!destinationId) {
    return <Text fontSize={12} color="muted" style={{ textAlign: "center" }}>
      Select a destination to view instances
    </Text>;
  }

  const totalCapacity = instances.reduce((sum, inst) => sum + inst.capacity, 0);
  const totalPopulation = instances.reduce((sum, inst) => sum + inst.population, 0);
  const totalAvailable = instances.reduce((sum, inst) => sum + inst.available, 0);

  return isLoading ? null : (
    <VStack width="full" spacing={4} padding={8} borderRadius={8} bg="surface">
      <HStack justify="between" align="center" spacing={2}>
        <Text fontSize={16} fontWeight={600}>
          Instances: {instances.length}
        </Text>
        <Text fontSize={12} color="muted">
          {totalAvailable} / {totalCapacity} places available
        </Text>
      </Hstack>

      <Spacer height={4} />

      <Text fontSize={11} color="muted">
        Destination: {destinationId}
      </Text>

      {instances.length === 0 ? (
        <Text fontSize={12} color="muted" style={{ textAlign: "center" }}>
          No instances available. Try creating one?
        </Text>
      ) : (
        <VStack spacing={2} width="100%">
          {instances.map((inst) => (
            <HStack
              justify="between"
              align="center"
              spacing={2}
              key={inst.id}
              bg="muted"
              borderRadius={4}
              p={2}
              style={{ marginBottom: 4 }}
            >
              <VStack spacing={1}>
                <Text fontSize={13} fontWeight={500}>
                  {inst.kind}
                </Text>
                <Text fontSize={10} color="muted">
                  Pop: {inst.population}/{inst.capacity}
                </Text>
                {inst.leaseExpired && (
                  <Badge status="critical">Lease expired</Badge>
                )}
              </VStack>
              <VStack spacing={1}>
                <Text fontSize={12} color="muted">
                  Gateway: {inst.gatewayId || "—"}
                </Text>
                <Text fontSize={10} color="muted">
                  Created: {new Date(inst.createdAt * 1000).toLocaleTimeString()}
                </Text>
              </VStack>
              <Badge status={inst.available > 0 ? "success" : "critical"}>
                {inst.available} available
              </Badge>
            </Hstack>
          ))}
        </VStack>
      )}

      <Spacer height={4} />

      <HStack justify="between" spacing={2}>
        <Text fontSize={10} color="muted">Total:</Text>
        <Text fontSize={10} color="muted">
          {totalPopulation} / {totalCapacity} across {instances.length} instances
        </Text>
      </Hstack>

      <Spacer height={4} />
      <Button onClick={refetch} size="small">
        Refresh
      </Button>
    </VStack>
  );
}