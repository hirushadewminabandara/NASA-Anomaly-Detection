import { redirect } from "next/navigation";

// The candidate list is the app entry point (Phase 1 spec section 7).
export default function Home() {
  redirect("/candidates");
}
