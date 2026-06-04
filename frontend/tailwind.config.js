/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        accent: { DEFAULT: "#FF3621", hover: "#E62F1B" },
      },
    },
  },
  plugins: [],
};
