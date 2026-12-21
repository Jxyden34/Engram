import type { Metadata, Viewport } from "next";
import "./globals.css";
import "./workspace.css";
import { DisplayProvider } from "@/components/DisplayPreferences";
import Shell from "@/components/Shell";
import {BrandingProvider} from '@/components/Branding';

export const metadata: Metadata = {
  title: "Engram",
  description: "Self-hosted personal memory and AI context platform",
  applicationName: "Engram",
  appleWebApp: { capable: true, statusBarStyle: "black-translucent", title: "Engram" },
  icons: { icon: [{ url: "/favicon.png", type: "image/png" }], apple: "/apple-touch-icon.png" },
};

export const viewport: Viewport = { themeColor: "#130e16" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <head><meta name="apple-mobile-web-app-capable" content="yes" /></head>
      <body>
        <BrandingProvider><DisplayProvider><Shell>{children}</Shell></DisplayProvider></BrandingProvider>
      </body>
    </html>
  );
}
