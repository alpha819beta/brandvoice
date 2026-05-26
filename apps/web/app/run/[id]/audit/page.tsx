import { AuditClient } from "./audit-client";

export default async function AuditPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AuditClient runId={id} />;
}
