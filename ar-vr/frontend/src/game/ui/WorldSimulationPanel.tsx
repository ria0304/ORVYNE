"use client";

import { useWorldSimulation } from "../runtime/useWorldSimulation";
import { use } from "react";
import { HStack, VStack, Text, Badge, ProgressBar, Spacer } from "@designkit/react";

export function WorldSimulationPanel() {
  const {
    day,
    runStatus,
    stepStatuses,
    districts,
    recentEvents,
    familySummary,
    economySummary,
    isLoading,
  } = useWorldSimulation();

  return isLoading ? null : (
    <VStack width="full" spacing={4} padding={8} borderRadius={8} bg="surface">
      <HStack justify="between" align="center" spacing={2}>
        <Text fontSize={16} fontWeight={600}>
          World Simulation Day {day}
        </Text>
        <Badge status={runStatus} />
      </HStack>

      <HStack justify="between" spacing={2}>
        <Text>Run Status:</Text>
        <Text fontSize={12} color="muted">
          {runStatus}
        </Text>
      </HStack>

      <Text fontSize={12} color="muted">
        Steps: {Object.keys(stepStatuses).length} {"•"}
        {Object.values(stepStatuses).filter((s) => s === "completed").length} completed
      </Text>

      <Spacer height={4} />

      <Hstack justify="between" spacing={2}>
        <Text fontSize={12} color="muted">
          Districts: {districts.length}
        </Text>
        <Text fontSize={12} color="muted">
          Population: {districts.reduce((sum, d) => sum + d.population, 0)}
        </Text>
      </Hstack>

      <Spacer height={4} />

      <Hstack justify="between" spacing={2}>
        <Text fontSize={12} color="muted">
          Families: {familySummary.totalFamilies}
        </Text>
        <Text fontSize={12} color="muted">
          Members: {familySummary.totalMembers}
        </Text>
      </Hstack>

      <Spacer height={4} />

      <Hstack justify="between" spacing={2}>
        <Text fontSize={12} color="muted">
          Growth: {economySummary.growthTrend}
        </Text>
        <Text fontSize={12} color="muted">
          Avg Land Value: {Math.round(economySummary.avgLandValue)}
        </Text>
      </Hstack>

      <Spacer height={4} />

      <Text fontSize={11} color="muted">
        Recent Events:
      </Text>
      {recentEvents.slice(0, 5).map((event) => (
        <Text key={event.id} fontSize={10} color="muted" style={{ marginRight: 8 }}>
          {event.title}
        </Text>
      ))}

      <Spacer height={8} />
    </VStack>
  );
}