# PaperMark — AI Past-Paper Marker

Phone-first past-paper marking app. Students photograph questions and their written answers, identify the exact exam paper, and receive feedback only after an exact official or student-supplied mark scheme has been checked.

## Deploy
Python 3.11+, Flask, Gunicorn. Build: `pip install -r requirements.txt`. Start: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 180`.

Required server secret: `OPENAI_API_KEY`. Optional search secret: `TAVILY_API_KEY`. Never put secrets in source control or frontend JavaScript.

Health endpoint: `/api/health`. This is a revision aid, not an official examiner result. Before broad public release, add authentication, shared rate limits, abuse protection, privacy/retention controls, monitoring, and a privacy notice.