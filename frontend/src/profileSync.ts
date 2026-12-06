import type { Profile } from "./types";

export function requireConfirmedProfile(profile: Profile): string {
  if (profile.backendProfileId) return profile.backendProfileId;
  throw new Error("请先在档案页确认画像。");
}
