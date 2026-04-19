import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ClinicalOS — Agentic Clinical Workflow System",
  description:
    "AI-Orchestrated Autonomous Clinical Workflow System for modern hospital administration. Powered by dual-model AI routing (DeepSeek-R1 + Gemini Flash).",
  keywords: ["hospital management", "clinical workflow", "AI orchestration", "ICU management"],
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <head>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
      </head>
      <body className="antialiased">{children}</body>
    </html>
  );
}
