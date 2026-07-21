import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = { title: "SpatialMind | Your space, understood.", description: "Intelligent digital twins for real-world spaces." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
