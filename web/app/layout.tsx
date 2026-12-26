import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "Quantara",
  description: "NSE research and paper-trading console. Paper only.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
