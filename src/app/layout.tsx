import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Ahaia - Social Learning Platform",
  description: "Transform content into engaging TikTok/Instagram style learning reels",
};

// Runs before first paint so a saved light theme doesn't flash dark on load.
const APPLY_SAVED_THEME = `try{if(localStorage.getItem('ahaia-theme')==='light')document.documentElement.dataset.theme='light'}catch(e){}`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    // The script below may change data-theme before React hydrates, hence suppressHydrationWarning.
    <html lang="en" data-theme="dark" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: APPLY_SAVED_THEME }} />
      </head>
      <body
        className={`${geistSans.variable} ${geistMono.variable} antialiased bg-canvas text-white min-h-screen`}
      >
        {children}
      </body>
    </html>
  );
}
