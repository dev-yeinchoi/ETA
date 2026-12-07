import "./globals.css";
import type { ReactNode } from "react";

export const metadata = {
  title: "ETA — Evidence Trace Assistant",
  description: "내 논문의 인용이 지금의 주장을 원문으로 뒷받침하는지 확인하는 연구 도구",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  );
}
