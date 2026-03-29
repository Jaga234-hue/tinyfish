# tinyfish
# MarketPulse Analyzer 🚀

MarketPulse Analyzer is an AI-powered product launch intelligence tool that performs real-time sentiment analysis across multiple social platforms. It orchestrates complex scraping and machine learning workflows to deliver rich insights, top trending keywords, and competitor comparisons through a sleek dashboard.

## Overview

The system is built on two primary components:
1. **Frontend**: A modern, responsive Flutter desktop/web dashboard.
2. **Backend**: A robust FastAPI Python service powered by LangGraph for agentic workflow orchestration.

### Key Features
* **Agentic Query Generation**: Uses Google Gemini to generate diverse and strategic search queries (general, complaints, comparisons, news) for deep-dive analysis.
* **Multi-Platform Stealth Scraping**: Leverages the TinyFish Engine across parallel thread pools to scrape X (Twitter), YouTube, Reddit, and Google simultaneously.
* **On-device Sentiment & ML**: Infers positive, negative, and neutral sentiments directly through local ML models, while automatically categorizing common negative complaints (e.g., price, bugs, support).
* **Real-time Streaming**: Uses Server-Sent Events (SSE) combined with an SQLite database queue to push live progress logs directly to your dashboard's terminal UI while the LangGraph agents run.
* **Rich Analytics Dashboard**: Visualizes data through beautiful pie charts, bar charts, line graphs, word clouds, and overall sentiment scoring.

---

## Architecture Diagram & Flow

1. **Flutter Request** → `POST /analyze` (Frontend initiates the job)
2. **FastAPI Background Task** → Starts the LangGraph execution payload.
3. **LangGraph Nodes**:
   * `fetch_trends` (Gemini API)
   * `scrape_platforms` (TinyFish custom APIs)
   * `analyze_sentiment` (Local ML Processing)
   * `aggregate` (Data reduction)
   * `save_results` (SQLite storage)
4. **SSE Stream** → `GET /stream/{job_id}` (Frontend receives live logs directly from the SQLite `JobProgress` table without polling delays).
5. **Dashboard Renders** → `GET /results/{job_id}` (Final charts and distribution tables are drawn).

---

## Getting Started

### Prerequisites
* Python 3.10+
* Flutter SDK (3.x+)
* API Keys for TinyFish and Google Gemini

### Environment Variables
In the `backend` directory, create a `.env` file with your credentials:
```env
GOOGLE_API_KEY=your_gemini_api_key_here
TINYFISH_API_KEY_1=your_tinyfish_key_1
TINYFISH_API_KEY_2=your_tinyfish_key_2
TINYFISH_API_KEY_3=your_tinyfish_key_3
TINYFISH_API_KEY_4=your_tinyfish_key_4
```

### 1. Start the Backend (FastAPI)

Navigate to the backend folder and start the server:

```bash
cd backend
# Activate your virtual environment
.venv\Scripts\activate
# Install requirements if haven't already
pip install -r requirements.txt
# Run the FastAPI server
python server.py
```
*(The server will run on `http://127.0.0.1:8000`)*

### 2. Start the Frontend (Flutter)

Open a new terminal, navigate to the frontend folder, and launch the app:

```bash
cd frontend/market_dash
flutter run -d chrome
```
*(You can also compile it for Windows Desktop or target an Android emulator. If testing on Android, remember to change the API base URL from `127.0.0.1` to `10.0.2.2`).*

---

## Troubleshooting

* **Internal Server Error (500) when clicking Start**: 
  Ensure your `marketpulse.db` SQLite database is up to date. If you recently pulled changes, you may need to delete the `marketpulse.db` file so SQLAlchemy can rebuild it with the newest columns (like the `platforms` JSON array).
* **Failed to Fetch (ClientException)**: 
  This indicates a fundamental CORS or Network connectivity issue. Ensure your backend `server.py` is running and that `allow_credentials=False` is set in the `CORSMiddleware`.

---

*Built with ❤️ using LangGraph, FastAPI, and Flutter.*
