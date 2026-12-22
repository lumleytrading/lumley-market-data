# Lumley market data

Public market prices for lumleytrading.com and lumleywealth.com. A scheduled GitHub job runs `update_markets.py` every weekday, downloads the last five years of daily prices for 23 markets from Yahoo Finance, and saves them as `markets_data.json`. The two sites read that file directly, so nothing needs to be run or uploaded by hand.

Price return only, in each market's own currency. For education, not financial advice.
