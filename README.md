# PaperMark — Free Manual Marking Workspace

PaperMark is a phone-friendly revision workspace. Students can:
- Take a photo directly with a phone/tablet camera or choose existing photos.
- Add several question/answer photos, and optionally a paper front-cover photo.
- Open a matching official mark scheme PDF in the browser.
- Record marks for each question, add examiner-style feedback notes, and calculate totals and percentages.
- Save mark entries locally in the browser and download or print a report.

## Completely free mode

This version makes **no paid API calls**, requires **no API keys**, and does not use AI marking or automatic mark-scheme searches. The student manually compares their answer with the exact matching mark scheme and records the marks. Photos and PDF files remain in the browser and are not uploaded to the server. Marks and notes are stored in that browser's local storage.

## Run locally

Python 3.11+:
```bash
pip install -r requirements.txt
gunicorn app:app --bind 0.0.0.0:10000
```

## Render

The included `render.yaml` uses Render's Free web-service plan. Free hosting has limits (including spin-down after inactivity), and Render's monthly included usage/bandwidth limits apply. The site itself makes no external paid API calls. Do not upgrade the Render service or add paid add-ons if you want to keep hosting at $0.

PaperMark is an independent revision aid, not affiliated with Pearson, Cambridge International or AQA. It is not an automated examiner.
