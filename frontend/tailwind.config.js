/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: ["class"],
  content: [
    "./pages/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./app/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    container: {
      center: true,
      padding: "2rem",
    },
    extend: {
      colors: {
        // Clinical navy sidebar
        navy: {
          DEFAULT: "#0A2540",
          50: "#EEF4FF",
          100: "#D8E7FF",
          200: "#B0CEFF",
          300: "#7AAEFF",
          400: "#4187FF",
          500: "#2E7CF6",
          600: "#1A5FC2",
          700: "#1348A0",
          800: "#0E3580",
          900: "#0A2540",
        },
        // Clinical teal for positive metrics
        teal: {
          DEFAULT: "#00A878",
          50: "#E6FBF5",
          100: "#B3F1DF",
          500: "#00A878",
          600: "#008A62",
          700: "#006B4C",
        },
        // Status palette
        critical: "#E53935",
        warning: "#FFB300",
        success: "#00A878",
        // Neutrals
        surface: "#F8FAFC",
        border: "#E2E8F0",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
      },
      borderRadius: {
        lg: "0.5rem",
        md: "0.375rem",
        sm: "0.25rem",
      },
      keyframes: {
        "fade-in": {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        pulse_critical: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.4" },
        },
      },
      animation: {
        "fade-in": "fade-in 0.3s ease-out",
        "pulse-critical": "pulse_critical 1.5s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
