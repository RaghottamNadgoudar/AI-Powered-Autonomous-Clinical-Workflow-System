"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import { useAuthStore } from "@/store/auth-store";
import { useSetupStore } from "@/store/setup-store";
import { configService } from "@/services/config.service";
import { AppSidebar } from "@/components/layout/sidebar";
import { AppHeader } from "@/components/layout/header";

// Dynamically import ChatInterface so it's NOT included in the initial layout chunk.
const ChatInterface = dynamic(
  () => import("@/components/chat/chat-interface").then((m) => m.ChatInterface),
  { ssr: false }
);

export default function PlatformLayout({ children }: { children: React.ReactNode }) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const router = useRouter();
  const setConfigStatus = useSetupStore((s) => s.setConfigStatus);
  const hospitalName = useSetupStore((s) => s.hospitalName);

  useEffect(() => {
    if (!isAuthenticated) {
      router.replace("/login");
    }
  }, [isAuthenticated, router]);

  // Hydrate hospital branding on every authenticated session
  useEffect(() => {
    if (isAuthenticated && !hospitalName) {
      configService.getStatus().then(setConfigStatus).catch(() => {});
    }
  }, [isAuthenticated, hospitalName, setConfigStatus]);

  if (!isAuthenticated) return null;

  return (
    <div className="flex min-h-screen">
      <AppSidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <AppHeader />
        <main className="flex-1 p-4 md:p-6 overflow-auto">
          {children}
        </main>
      </div>
      <ChatInterface />
    </div>
  );
}
