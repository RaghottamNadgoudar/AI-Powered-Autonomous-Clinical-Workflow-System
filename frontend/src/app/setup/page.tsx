"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, HeartPulse } from "lucide-react";
import { SetupWizard } from "@/components/setup/SetupWizard";
import { configService } from "@/services/config.service";
import type { SetupPhase } from "@/store/setup-store";

export default function SetupPage() {
  const router = useRouter();
  const [phase, setPhase] = useState<SetupPhase | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    configService
      .getStatus()
      .then((status) => {
        // If already configured, bounce to main app
        if (status.is_configured || status.phase === "complete") {
          router.replace("/");
          return;
        }
        setPhase(status.phase as SetupPhase);
      })
      .catch(() => {
        // If API is unreachable default to bootstrap phase
        setPhase("bootstrap");
      })
      .finally(() => setLoading(false));
  }, [router]);

  if (loading || phase === null) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="flex flex-col items-center gap-4">
          <div className="h-12 w-12 rounded-2xl bg-primary/10 flex items-center justify-center">
            <HeartPulse className="h-6 w-6 text-primary" />
          </div>
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          <p className="text-sm text-muted-foreground">Loading setup wizard…</p>
        </div>
      </div>
    );
  }

  return <SetupWizard initialPhase={phase} />;
}
