import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "SpatialMind | Room capture, simulation and robotics",
  description: "Reconstruct room recordings, inspect objects and materials, explore disaster scenarios, and export environments for Gazebo robot missions.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
