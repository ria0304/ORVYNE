"use client";

import { useEffect, useState } from "react";
import { useGameRuntime } from "./useGameRuntime";
import { useQuery } from "@tanstack/react-query";

export interface WorldSimulationSlice {
  day: number;
  runStatus: "idle" | "running" | "completed" | "failed";
  stepStatuses: Record<string, "pending" | "running" | "completed" | "failed">;
  districts: WorldDistrictSlice[];
  recentEvents: SimulationEventSlice[];
  familySummary: FamilySummarySlice;
  economySummary: EconomySummarySlice;
}

export interface WorldDistrictSlice {
  districtId: string;
  destinationId: string;
  name: string;
  population: number;
  developmentLevel: number;
  landValue: number;
  growthRate: number;
  attractiveness: number;
}

export interface SimulationEventSlice {
  id: string;
  type: string;
  title: string;
  day: number;
}

export interface FamilySummarySlice {
  totalFamilies: number;
  totalMembers: number;
  generations: number;
  recentPartnerships: number;
  recentBirths: number;
}

export interface EconomySummarySlice {
  totalDistricts: number;
  avgLandValue: number;
  totalPopulation: number;
  growthTrend: "growing" | "stable" | "declining";
}

export function useWorldSimulation() {
  const { api } = useGameRuntime();
  const [slice, setSlice] = useState<WorldSimulationSlice>({
    day: 0,
    runStatus: "idle",
    stepStatuses: {},
    districts: [],
    recentEvents: [],
    familySummary: {
      totalFamilies: 0,
      totalMembers: 0,
      generations: 0,
      recentPartnerships: 0,
      recentBirths: 0,
    },
    economySummary: {
      totalDistricts: 0,
      avgLandValue: 0,
      totalPopulation: 0,
      growthTrend: "stable",
    },
  });

  const { data, isLoading, isError } = useQuery<
    WorldSimulationSlice,
    Error
  >(
    ["world-simulation", slice.day],
    async () => {
      const response = await api.get(`/world/simulation?day=${slice.day}`);
      return response.data;
    },
    {
      refetchInterval: 5000,
      refetchOnWindowFocus: false,
      staleTime: 3000,
    }
  );

  useEffect(() => {
    if (data) {
      setSlice({
        day: data.day,
        runStatus: data.status,
        stepStatuses: data.step_statuses || {},
        districts: (data.districts || []).map((d: any) => ({
          districtId: d.district_id,
          destinationId: d.destination_id,
          name: d.name,
          population: d.population || 0,
          developmentLevel: d.development_level || 1,
          landValue: d.land_value || 0,
          growthRate: d.growth_rate || 0,
          attractiveness: d.attractiveness || 0,
        })),
        recentEvents: (data.recent_events || []).map((e: any) => ({
          id: e.event_id || "",
          type: e.event_type || "",
          title: e.title || "",
          day: e.day || 0,
        })),
        familySummary: {
          totalFamilies: data.families_count || 0,
          totalMembers: data.members_count || 0,
          generations: data.generations || 1,
          recentPartnerships: data.partnerships || 0,
          recentBirths: data.births || 0,
        },
        economySummary: {
          totalDistricts: data.districts_count || 0,
          avgLandValue: (data.avg_land_value || 0),
          totalPopulation: data.population || 0,
          growthTrend: (data.growth_trend || "stable") as "growing" | "stable" | "declining",
        },
      });
    }
  }, [data]);

  return {
    ...slice,
    isLoading,
    isError,
    refresh: () => setSlice((s) => ({ ...s, day: s.day + 1 })),
  };
}