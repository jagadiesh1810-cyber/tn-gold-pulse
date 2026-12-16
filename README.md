# TN Gold Pulse

Mobile-first Full-Stack PWA predicting upcoming Tamil Nadu (Chennai MJDMA) 22K and 24K retail gold rates from live `XAU/USD`, `USD/INR`, and official Chennai morning/evening board rates.

## Features
- **Live Feeds:** Real-time `XAU/USD`, intraday `USD/INR`, and Chennai MJDMA 22K/24K rates + 10-day history.
- **Morning-Anchored Prediction:** Anchors to today's official Chennai MJDMA fix and projects tomorrow's change (`BUY NOW`, `WAIT`, `NEUTRAL`).
- **Bidirectional Target Alerts:** Add multiple 22K price targets (`One-Time` or `Every Hit`), firing Telegram notifications when crossed up or down.
- **Mobile PWA:** Installable on Android/iOS home screens.

## Free Cloud Deployment (24/7 Mobile + Telegram)

### 1. Backend on Render (Free)
1. Push this repo to GitHub.
2. On [Render](https://render.com), click **New → Blueprint** (or **New → Web Service** using `backend/Dockerfile`).
3. Add environment variables in Render:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - (Optional) `GOLD_API_KEY`, `FOREX_API_KEY`
4. Copy your Render URL (e.g. `https://tn-gold-pulse-api.onrender.com`).
5. *(Optional Keep-Alive)* On [cron-job.org](https://cron-job.org), schedule a free GET request to `https://your-render-url/api/health` every 10 minutes so Render's free tier stays awake for 24/7 Telegram alerts.

### 2. Frontend PWA on Vercel (Free)
1. On [Vercel](https://vercel.com), import the GitHub repo and set **Root Directory** to `frontend`.
2. Add Environment Variable:
   - `VITE_API_BASE_URL` = `https://your-render-url` (no trailing slash)
3. Deploy and open the Vercel HTTPS URL on your phone → **Install app / Add to Home Screen**.
