name: Daily Stock Agent
on:
  schedule:
    - cron: '30 12 * * 1-5'   # 6:00 PM IST, Mon-Fri
  workflow_dispatch:           # lets you run it manually anytime
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: pip install yfinance vaderSentiment requests
      - run: python agent.py
        env:
          TELEGRAM_TOKEN: ${{ secrets.TELEGRAM_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
