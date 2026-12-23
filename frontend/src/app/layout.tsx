import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { WakeBackend } from "@/components/app/wake-backend";
import { Providers } from "@/components/providers";

import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "PolicyDesk", template: "%s · PolicyDesk" },
  description: "Commercial insurance policy administration (sandbox demo with fictional data).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full bg-background text-foreground">
        <WakeBackend />
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
