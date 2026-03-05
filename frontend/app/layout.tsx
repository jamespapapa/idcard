import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "K-ID OCR PoC",
  description: "모바일 웹 기반 한국 신분증 OCR 품질 중심 PoC"
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  );
}
