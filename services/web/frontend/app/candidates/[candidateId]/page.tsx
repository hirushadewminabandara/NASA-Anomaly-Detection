import CandidateDetail from "../../../components/CandidateDetail";

// Next 15: params is a Promise (async request APIs).
export default async function CandidatePage({
  params,
}: {
  params: Promise<{ candidateId: string }>;
}) {
  const { candidateId } = await params;
  return <CandidateDetail candidateId={candidateId} />;
}
