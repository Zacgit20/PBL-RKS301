/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/templates/**/*.html",
    "./app/static/**/*.js",
  ],
  safelist: [
    ...Array.from({ length: 101 }, (_, i) => `h-[${i}%]`),
    "bg-blue-50/50",
    "opacity-50",
    "cursor-not-allowed",
    "hidden",
  ],
  theme: {
    extend: {},
  },
  plugins: [],
};
