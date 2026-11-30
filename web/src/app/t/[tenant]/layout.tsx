import { Shell } from "@/components/shell";

export default function TenantLayout({ children }: LayoutProps<"/t/[tenant]">) {
  return <Shell>{children}</Shell>;
}
