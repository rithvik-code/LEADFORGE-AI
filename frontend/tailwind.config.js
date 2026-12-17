/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#07070f",
          900: "#0b0b17",
          850: "#0f1020",
          800: "#14152a",
          700: "#1b1d36",
          600: "#272a4a",
        },
        forge: {
          violet: "#8b5cf6",
          purple: "#a855f7",
          cyan: "#22d3ee",
          teal: "#2dd4bf",
          pink: "#f472b6",
          amber: "#f59e0b",
        },
      },
      fontFamily: {
        sans: ['"Inter"', '"Segoe UI"', "system-ui", "-apple-system", "sans-serif"],
        display: ['"Inter"', '"Segoe UI"', "system-ui", "-apple-system", "sans-serif"],
        mono: ['"JetBrains Mono"', '"Cascadia Code"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        glow: "0 0 40px -12px rgba(139, 92, 246, 0.55)",
        panel: "0 24px 60px -32px rgba(0, 0, 0, 0.8)",
      },
      backgroundImage: {
        "forge-radial":
          "radial-gradient(circle at 15% 0%, rgba(139,92,246,0.16), transparent 32%), radial-gradient(circle at 85% 8%, rgba(34,211,238,0.09), transparent 30%), radial-gradient(circle at 50% 100%, rgba(168,85,247,0.08), transparent 40%)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-400px 0" },
          "100%": { backgroundPosition: "400px 0" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.35s ease-out both",
        shimmer: "shimmer 1.5s linear infinite",
      },
    },
  },
  plugins: [],
};
