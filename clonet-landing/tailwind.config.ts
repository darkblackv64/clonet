import type { Config } from 'tailwindcss';

const config: Config = {
  content: [
    './app/**/*.{js,ts,jsx,tsx,mdx}',
    './components/**/*.{js,ts,jsx,tsx,mdx}',
    './lib/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        bg: '#181818',
        line: '#373737',
        'text-muted': 'rgba(255, 255, 255, 0.75)',
        'text-dark': '#111',
      },
      fontFamily: {
        sans: ['CPCompany', 'var(--font-dm-sans)', 'DM Sans', 'system-ui', 'sans-serif'],
      },
      spacing: {
        'layout-side': '125px',
        'header-height': '80px',
        15: '60px',
      },
    },
  },
  plugins: [],
};

export default config;
