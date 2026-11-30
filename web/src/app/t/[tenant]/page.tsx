import { redirect } from "next/navigation";

export default async function TenantIndex({ params }: PageProps<"/t/[tenant]">) {
  const { tenant } = await params;
  redirect(`/t/${tenant}/overview`);
}
