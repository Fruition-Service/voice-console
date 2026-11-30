"use client";

import { createContext, useContext } from "react";
import type { Me, Tenant } from "@/lib/api";

export type ConsoleState = {
  me: Me;
  tenants: Tenant[];
  tenant: Tenant;
  debug: boolean; // admin-only: raw codes, payloads, latencies
};

export const ConsoleContext = createContext<ConsoleState | null>(null);

export function useConsole(): ConsoleState {
  const ctx = useContext(ConsoleContext);
  if (!ctx) throw new Error("useConsole must be used inside the console shell");
  return ctx;
}
