import { NotBuilt, PageHeader } from "@/components/ui";

export default function OverviewPage() {
  return (
    <>
      <PageHeader
        eyebrow="Overview"
        title="Funnel and"
        accent="health"
        meta="Imported → ready → called → qualified → transferred"
      />
      <NotBuilt
        title="Funnel, drop-out reasons, decision speed and cost per call"
        needs={["Post-call webhook from ElevenLabs", "Call ledger (one row per call)"]}
      />
    </>
  );
}
