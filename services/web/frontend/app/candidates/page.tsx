import type { Metadata } from "next";
import CandidateList from "../../components/CandidateList";

export const metadata: Metadata = {
  title: "Candidates | ASTRA",
};

export default function CandidatesPage() {
  return <CandidateList />;
}
