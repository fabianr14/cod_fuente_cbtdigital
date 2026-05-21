/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./core/templates/**/*.html",
    "./core/static/**/*.js",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
      },
      colors: {
        brand: {
          red: '#CC0000',
          dark: '#1D1D1F',
          gray: '#86868B',
          bg: '#F5F5F7',
          surface: '#FFFFFF',
          border: '#E5E5E5',
        }
      },
      boxShadow: {
        'apple': '0 4px 12px rgba(0, 0, 0, 0.05)',
        'apple-hover': '0 8px 24px rgba(0, 0, 0, 0.08)',
      }
    },
  },
  plugins: [],
}
