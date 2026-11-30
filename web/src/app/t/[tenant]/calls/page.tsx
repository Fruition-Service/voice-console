import { NotBuilt, PageHeader } from "@/components/ui";

export default function CallsPage() {
  return (
    <>
      <PageHeader
        eyebrow="Calls"
        title="Every call,"
        accent="with evidence"
        meta="Outcome, reason, transcript, closer summary, evaluations and scanner findings"
      />
      <NotBuilt
        title="Call ledger and call detail"
        needs={["Post-call webhook from ElevenLabs", "Ledger tables", "Scanner results"]}
      />
    </>
  );
}
