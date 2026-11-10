const plugin = require('tailwindcss/plugin');
const defaults = require('tailwindcss/colors');

/*
 * Theming: every colour scale the app uses resolves to a CSS variable, and the
 * variables change with <html data-theme="dark|light">. Existing classes such as
 * `text-slate-300` or `border-white/10` therefore follow the theme by themselves.
 *
 * `white` means "strongest text colour" and flips to dark in light mode. For text
 * that sits on a solid colour and must stay fixed, use `on-accent` or `on-lime`.
 */

const STEPS = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950];

// Electric Grape neutrals, kept separately for each theme so light mode can be tuned.
const INK_DARK = {
  50: '#f5f3ff', 100: '#edeafb', 200: '#dcd7f2', 300: '#c4bde3', 400: '#9d94c4', 500: '#8279ac',
  600: '#544b7a', 700: '#3a3260', 800: '#2e2650', 900: '#1a1433', 950: '#0d0a1a',
};
const INK_LIGHT = {
  50: '#1a1033', 100: '#241a45', 200: '#33285a', 300: '#453a6e', 400: '#5b5085', 500: '#6f6599',
  600: '#a79fc9', 700: '#d6d0ec', 800: '#e6e1f7', 900: '#f1eefb', 950: '#faf8ff',
};

const LIME = {
  50: '#f9ffe8', 100: '#f3ffd1', 200: '#e8ffa3', 300: '#d9ff70', 400: '#c6ff3d', 500: '#a3e635',
  600: '#84cc16', 700: '#4d7c0f', 800: '#3f6212', 900: '#365314', 950: '#1a2e05',
};

const ACCENT_RAMPS = {
  grape: defaults.violet,
  pink: defaults.pink,
  lime: LIME,
  amber: defaults.amber,
  red: defaults.red,
  rose: defaults.rose,
  cyan: defaults.cyan,
};

// Light mode reuses each accent ramp with its ends swapped: pale text steps become
// dark enough to read on white, and deep tint steps become pale. 500-700 stay fixed
// so solid buttons look the same in both themes.
const LIGHT_STEP = {
  50: 950, 100: 900, 200: 800, 300: 700, 400: 700, 500: 500,
  600: 600, 700: 700, 800: 200, 900: 100, 950: 50,
};

const SURFACES = {
  dark: { canvas: '#0d0a1a', panel: '#130f26', surface: '#1a1433', raised: '#241c45', ink: '#f5f3ff', shade: '#000000' },
  light: { canvas: '#faf8ff', panel: '#ffffff', surface: '#ffffff', raised: '#f1eefb', ink: '#1a1033', shade: '#9482c8' },
};

const toRgb = (hex) => {
  const value = parseInt(hex.slice(1), 16);
  return `${(value >> 16) & 255} ${(value >> 8) & 255} ${value & 255}`;
};

const variablesFor = (theme) => {
  const variables = { 'color-scheme': theme };
  Object.entries(SURFACES[theme]).forEach(([name, hex]) => {
    variables[`--${name}`] = toRgb(hex);
  });
  STEPS.forEach((step) => {
    variables[`--neutral-${step}`] = toRgb((theme === 'dark' ? INK_DARK : INK_LIGHT)[step]);
    Object.entries(ACCENT_RAMPS).forEach(([name, ramp]) => {
      variables[`--${name}-${step}`] = toRgb(ramp[theme === 'dark' ? step : LIGHT_STEP[step]]);
    });
  });
  return variables;
};

const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;
const scale = (name) => Object.fromEntries(STEPS.map((step) => [step, token(`${name}-${step}`)]));

module.exports = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: token('canvas'),
        panel: token('panel'),
        surface: token('surface'),
        raised: token('raised'),
        shade: token('shade'),
        white: token('ink'),
        'on-accent': '#ffffff',
        'on-lime': '#14200a',
        primary: token('grape-500'),
        accent: token('pink-400'),

        // Neutrals
        slate: scale('neutral'),
        gray: scale('neutral'),
        neutral: scale('neutral'),
        // Electric purple
        blue: scale('grape'),
        indigo: scale('grape'),
        violet: scale('grape'),
        purple: scale('grape'),
        grape: scale('grape'),
        // Hot pink
        sky: scale('pink'),
        pink: scale('pink'),
        // Lime, used for wins and success
        emerald: scale('lime'),
        green: scale('lime'),
        teal: scale('lime'),
        lime: scale('lime'),
        // Status and topic colours
        amber: scale('amber'),
        yellow: scale('amber'),
        red: scale('red'),
        rose: scale('rose'),
        cyan: scale('cyan'),
      },
      animation: {
        'fade-in': 'fadeIn 0.5s ease-in-out',
        'slide-up': 'slideUp 0.5s ease-in-out',
        'pulse': 'pulse 2s infinite',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(20px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
        pulse: {
          '0%, 100%': { transform: 'scale(1)' },
          '50%': { transform: 'scale(1.05)' },
        },
      },
    },
  },
  plugins: [
    plugin(({ addBase, addComponents }) => {
      addBase({
        ':root, [data-theme="dark"]': variablesFor('dark'),
        '[data-theme="light"]': variablesFor('light'),
      });
      // Signature button fill. These stops keep white labels readable end to end.
      addComponents({
        '.bg-grape': { backgroundImage: `linear-gradient(to right, ${defaults.violet[600]}, ${defaults.pink[600]})` },
      });
    }),
  ],
};
