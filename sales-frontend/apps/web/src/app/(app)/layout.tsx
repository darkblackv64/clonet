import { Sidebar, SidebarProvider, SidebarToggle } from "@/components/layout";

export default function AppLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <SidebarProvider>
      <SidebarToggle />
      <Sidebar />
      {children}
    </SidebarProvider>
  );
}
