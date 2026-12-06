import "./globals.css";
import type { ReactNode } from "react";

export const metadata = { title: "Sensory Memories", description: "Anılarını yaşadığın gibi hatırla, videosunu izle." };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="tr">
      <body>{children}</body>
    </html>
  );
}
