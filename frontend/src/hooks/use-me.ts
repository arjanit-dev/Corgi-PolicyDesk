"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { User } from "@/types/api";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get<User>("auth/me"), staleTime: 5 * 60_000 });
}
