import { AppShell } from "@/components/app/shell";
import { DemoResetButton } from "@/features/demo-reset";

export default function BrokerLayout({ children }: { children: React.ReactNode }) {
  return <AppShell area="broker" footer={<DemoResetButton />}>{children}</AppShell>;
}
