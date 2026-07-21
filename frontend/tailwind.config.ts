import type { Config } from "tailwindcss";
const config: Config = { content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"], theme: { extend: { colors: { ink: "#332b27", panel: "#4b4039", mint: "#e5bd86", lavender: "#d8aeba" }, boxShadow: { glow: "0 20px 70px rgba(229,189,134,.16)" } } }, plugins: [] };
export default config;
