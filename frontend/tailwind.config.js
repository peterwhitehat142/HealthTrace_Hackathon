/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        sentinel: {
          red:    "#dc2626",
          amber:  "#d97706",
          yellow: "#ca8a04",
          green:  "#16a34a",
          dark:   "#ffffff",
          panel:  "#f8f9fa",
          border: "#e5e7eb",
          muted:  "#6b7280",
        },
      },
      animation: {
        pulse_red: "pulse_red 1s ease-in-out infinite",
      },
      keyframes: {
        pulse_red: {
          "0%, 100%": { opacity: "1", boxShadow: "0 0 0 0 rgba(220,38,38,0.7)" },
          "50%":      { opacity: "0.85", boxShadow: "0 0 0 8px rgba(220,38,38,0)" },
        },
      },
    },
  },
  plugins: [],
};
