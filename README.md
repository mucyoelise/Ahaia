# Ahaia - Social Media Style Learning Platform

Ahaia is a Next.js web application that transforms educational content into engaging, TikTok/Instagram-style short-form lessons. Instead of traditional video content, Ahaia uses animated text with various formatting styles (bold, italic, etc.) to create an engaging learning experience that mimics the feel of social media reels.

## Features

- **Content Transformation**: Paste any educational content and convert it into bite-sized, engaging lessons
- **Reel-Style Presentation**: Content is presented in a format similar to TikTok/Instagram reels
- **Animated Text**: Dynamic text animations with varied styling to maintain engagement
- **Interactive Controls**: Play, pause, and navigate through learning content
- **Responsive Design**: Works on both desktop and mobile devices

## Backend setup (first time)

The Flask backend lives in `backend/`. Its SQLite database is **not** in git — it's created
automatically the first time the backend starts.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env  — all values may stay blank
python seed.py                  # demo accounts (safe to re-run)
python app.py                   # http://localhost:5000
```

`seed.py` prints the demo account emails; their password is `DEMO_PASSWORD` from `backend/.env`,
or the local-dev default in `backend/seed.py` if that's blank. To start over with an empty
database, stop the backend, delete `backend/quiz_app.db`, then run `python seed.py` again.

AI simplification is optional: set `LLM_PROVIDER` and `LLM_API_KEY` in `backend/.env`
(see the comments there). Without them the app works the same, just without AI features.

Tests: `python -m pytest` in `backend/`, and `npm test` in the project root.

## Admin portal

Admins see every learner's progress at `/admin`, filter it (course, period, status, activity,
email) and download the filtered report as PDF or CSV. A "course" is a topic. Nobody can become
an admin through the website; run this in `backend/`:

```bash
python make_admin.py someone@example.com            # promote, or create if new
python make_admin.py someone@example.com --revoke   # back to a normal learner
```

Set a long random `SECRET_KEY` in `backend/.env` before deploying. It signs login tokens, so with
the blank default anyone could forge an admin login.

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
