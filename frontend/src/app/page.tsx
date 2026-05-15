"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth-store";
import { configService } from "@/services/config.service";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { HeartPulse, ArrowRight, Shield, Zap, Brain, Activity, Layers, Loader2 } from "lucide-react";

export default function LandingPage() {
  const { isAuthenticated, hydrate } = useAuthStore();
  const router = useRouter();
  const [checkingSetup, setCheckingSetup] = useState(true);

  useEffect(() => { hydrate(); }, [hydrate]);

  useEffect(() => {
    // Check system config first — redirect to setup if not configured
    configService.getStatus()
      .then((status) => {
        if (!status.is_configured) {
          router.replace("/setup");
        } else {
          setCheckingSetup(false);
        }
      })
      .catch(() => {
        // If API errors (e.g. new DB with no tables), treat as unconfigured → show setup wizard
        router.replace("/setup");
      });
  }, [router]);

  useEffect(() => {
    if (!checkingSetup && isAuthenticated) router.replace("/dashboard");
  }, [checkingSetup, isAuthenticated, router]);

  if (checkingSetup) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-primary/10 flex items-center justify-center">
            <HeartPulse className="h-5 w-5 text-primary" />
          </div>
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          <p className="text-xs text-muted-foreground">Checking system status…</p>
        </div>
      </div>
    );
  }

  const features = [
    { icon: Brain, title: "Dual-Model AI Routing", desc: "95% of queries handled by fast models, complex cases escalated to reasoning AI" },
    { icon: Layers, title: "Modular Deployment", desc: "Deploy only what you need — from a 20-bed clinic to 2,000-bed networks" },
    { icon: Shield, title: "Zero-Trust Security", desc: "Every request authenticated, scoped, and audit-logged with HIPAA compliance" },
    { icon: Zap, title: "Full Automation", desc: "AI agents replace manual coordination for beds, scheduling, and escalations" },
    { icon: Activity, title: "Real-time Intelligence", desc: "Live KPIs, predictive risk scoring, and proactive clinical alerts" },
  ];

  return (
    <div className="min-h-screen flex flex-col">
      {/* Nav */}
      <nav className="flex items-center justify-between px-6 py-4 border-b border-border/50 bg-background/80 backdrop-blur-md">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10">
            <HeartPulse className="h-5 w-5 text-primary" />
          </div>
          <span className="font-bold text-lg">Agentic Clinical OS</span>
        </div>
        <Button onClick={() => router.push("/login")} className="gap-2">
          Sign In <ArrowRight className="h-4 w-4" />
        </Button>
      </nav>

      {/* Hero */}
      <section className="flex-1 flex items-center justify-center px-6 py-20 relative overflow-hidden">
        <div className="absolute inset-0 -z-10">
          <div className="absolute -top-40 -left-40 h-[500px] w-[500px] rounded-full bg-primary/8 blur-[140px]" />
          <div className="absolute -bottom-40 -right-40 h-[500px] w-[500px] rounded-full bg-chart-2/8 blur-[140px]" />
        </div>
        <div className="max-w-3xl text-center space-y-6">
          <Badge variant="secondary" className="text-xs px-3 py-1 gap-1">
            <Zap className="h-3 w-3" /> AI-Orchestrated Clinical Platform
          </Badge>
          <h1 className="text-4xl sm:text-5xl lg:text-6xl font-bold tracking-tight leading-tight">
            The Intelligent Hospital{" "}
            <span className="bg-gradient-to-r from-primary via-chart-2 to-chart-4 bg-clip-text text-transparent">
              Operating System
            </span>
          </h1>
          <p className="text-lg text-muted-foreground max-w-2xl mx-auto">
            Replace fragmented workflows with a centralized agentic intelligence layer.
            Autonomous AI agents manage clinical operations, resource allocation, compliance,
            and staff workflows — from ICU to operating theater.
          </p>
          <div className="flex items-center justify-center gap-4 pt-2">
            <Button size="lg" onClick={() => router.push("/login")} className="gap-2">
              Get Started <ArrowRight className="h-4 w-4" />
            </Button>
            <Button size="lg" variant="outline" onClick={() => document.getElementById("features")?.scrollIntoView({ behavior: "smooth" })}>
              View Demo
            </Button>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="px-6 py-16 border-t border-border/50">
        <div className="max-w-5xl mx-auto">
          <h2 className="text-2xl font-bold text-center mb-10">Core Capabilities</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map((f) => (
              <div key={f.title} className="rounded-xl border border-border/60 p-5 hover:bg-accent/40 transition-colors">
                <f.icon className="h-8 w-8 text-primary mb-3" />
                <h3 className="font-semibold mb-1">{f.title}</h3>
                <p className="text-sm text-muted-foreground">{f.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="px-6 py-6 border-t border-border/50 text-center text-xs text-muted-foreground">
        © 2026 Agentic Clinical OS · AI-Orchestrated Autonomous Clinical Workflow System
      </footer>
    </div>
  );
}
