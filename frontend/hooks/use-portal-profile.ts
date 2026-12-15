"use client";

import { useEffect, useState } from "react";
import apiClient from "@/services/api-client";

/** The signed-in staff member's portal profile (``GET /me/profile``). */
export interface PortalProfile {
  name: string;
  employee_code: string;
  department: string | null;
  staff_type: string | null;
  /** False for non-teaching staff (office, housekeeping, security, …). */
  is_teaching: boolean;
  title: string | null;
  designation: string | null;
  shift_start: string | null;
  shift_end: string | null;
  phone: string | null;
  email: string | null;
}

export function usePortalProfile(): PortalProfile | null {
  const [profile, setProfile] = useState<PortalProfile | null>(null);
  useEffect(() => {
    let alive = true;
    // Fetched per mount (no module cache), so a different user signing in on
    // the same tab never sees the previous person's menu.
    apiClient
      .get<PortalProfile>("/api/v1/me/profile")
      .then((r) => {
        if (alive) setProfile(r.data);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  return profile;
}

/** Portal sections that only make sense for teaching staff. */
export const TEACHING_ONLY_HREFS: ReadonlySet<string> = new Set([
  "/my-day/productivity",
  "/my-day/weekend-plan",
  "/my-day/self-assessment",
  "/my-day/first-lecture",
]);
