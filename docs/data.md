# Data we can get, free

Nothing here has to be used. The list exists so that no good source is forgotten. "Dead ones included" matters most: without them every test looks too good. Start years are approximate.

| What | From when | Dead ones included | Where | Program |
|---|---|---|---|---|
| Coin prices, 86 coins to train with | 2017 | few | data-api.binance.vision | `app.market_data.ingest` |
| Every coin's daily prices, 481 coins | 2017 | yes, 96 | data.binance.vision | `research.all_coins` |
| Futures prices and fees, 363 coins | 2019 | yes | data.binance.vision | `research.all_futures` |
| Futures prices and fees of a second exchange, Bybit | 2020 | yes, nearly all | api.bybit.com/v5/market (kline, funding/history), no key | `research.two_exchanges --download` |
| Days on which locked coins become free, 369 projects | 2017 | few, today's version only | defillama-datasets.llama.fi/emissionsIndex, do not republish | `research/unlocks.py`, `data/unlocks` |
| Order books, trades, open bets of futures | 2020 to 2023 | partly | data.binance.vision | `research/` |
| Option trades (Bitcoin, Ethereum) | 21 Nov 2024 | yes | history.deribit.com | `research/gamma.py` |
| The same, but only the first day of every month | April 2019 | yes | datasets.tardis.dev (free without a key, do not republish) | `research/coin_insurance.py`, `data/options_coins` |
| Every daily option price of Nifty and Bank Nifty | 2001 | yes | huggingface.co/datasets/rissin/nse-options-intraday (exchange data, do not republish) | `data/options_india`, `research/options_data.py` |
| Hourly futures candles, ended ones included | Sep 2019 | yes | data.binance.vision, five days only in the daily files | `data/hourly` |
| Results of 4,048 traders' vaults | 2023 | yes | stats-data.hyperliquid.xyz | `research/follow_traders.py` |
| Blockchain activity; stablecoins | 2010; 2017 | - | community-api.coinmetrics.io; stablecoins.llama.fi | `research/` |
| US economy (interest rates, dollar, stress) | 1960s | - | fred.stlouisfed.org | `research/` |
| US groups by accounts, size, industry | 1926 | yes | Kenneth French's library (Dartmouth) | `research/company_groups.py`, `shares.py` |
| 212 published signals, fifths of US companies, months and days | 1926 | yes | huggingface.co/datasets/OpenSourceAP/CrossSection, CC BY 4.0 | `research/published_prepare.py` (on GitHub) |
| The same signals for every single US company (no prices) | 1926 | yes | the same place, 2 GB | - |
| US share prices, every company | 1962, honest only April 2014 to March 2018 | only then | Kaggle, Quandl WIKI | `data/shares_us/raw.npz` |
| US share prices, every company | 1994, honest only from October 2024 | only then | Hugging Face, defeatbeta | `data/shares_us/raw_new.npz` |
| All published accounts of US companies, as first filed | 2009 | yes | sec.gov (plain program name is accepted) | `research/sec_files.py`, `accounts.py` |
| Trades of company bosses in their own shares | 2006 | yes | sec.gov, Insider Transactions Data Sets | `research/insiders.py` |
| Indian share prices, 3,389 names | July 2017 | yes, 754 | huggingface.co/datasets/Abhishek9045/nse-bhavcopy-data, no licence: never republish | `research/shares_factory.py` |
| New listings in India: prices, requests, 1,036 companies | 2005 | yes | Kaggle, rohandeogaonkar/india-mainboard-ipos-20yr, CC BY 4.0 | `research/listings.py` |
| Buybacks in India: price, dates, guaranteed part for small holders, about 275 offers | 2018 | yes | chittorgarh.com, pages /buyback/NAME/NUMBER/ from its sitemap (robots.txt allows it; slow, 1.5 s apart, never republish); complete official lists per year: sebi.gov.in, "Buyback ... Final" PDFs | `research/buybacks.py` |
| Daily returns of whole share markets: USA, Europe, Japan, Asia-Pacific | 1926; 1990 | - | Kenneth French's library, `..._3_Factors_Daily_CSV.zip` | `research/published_timing.py` |
| Government bond yields, 1 to 30 years, daily | US 1961 (10 years: 1971), Japan 1974 (10 years: 1986), UK 1993, Germany 1997 | - | Federal Reserve `feds200628.csv`, Ministry of Finance Japan `jgbcme_all.csv`, Bank of England series IUDMNPY, Bundesbank series R10XX | `research/month_end_bonds.py`, files in `data/bonds` |
| Bets on events: 154 million trades, 17 million markets with results | June 2021 to Jan 2026 | yes | Hugging Face TrevorJS/kalshi-trades, 5.7 GB, CC BY 4.0. Not open to people in every country | not used |
| 153 published share signals, 93 countries, long minus short | up to 1988 | yes | jkpfactors.com, CC BY-NC 4.0 | not used |
| US bond yields; gold month ends; gold and bond funds | 1962; 1968 | - | FRED DGS10; Kaggle lbronchal and lsind18; defeatbeta | `research/calm.py` |
| Number of coins (market value / price), 484 of the 715 futures, over 90% of those traded on any day; 864 coins in all | 2018 | yes, 130 | community-api.coinmetrics.io, `CapMrktEstUSD` and `PriceUSD`, no key, CC BY-NC 4.0 | `research/dilution.py` |
| Income (fees) of the projects behind coins, 3,559 projects; locked money | 2018 | partly, and the past is often filled in later | api.llama.fi, no key | collected on 30 December 2026 |
| US short sales per share and day | 2009 | yes | cdn.finra.org, three files a day (FNSQ, FNYX, FNRA; the combined one is closed for old years) | `data/short_sales` |
| Headlines of 6 coin news pages | live | - | their RSS pages | `app/` (news) |
| The same headlines as they stood on past days | copies about every 15 minutes in March, April, May and October 2026, fewer in other months | yes | Internet Archive: list at web.archive.org/cdx/search/cdx, copy at web.archive.org/web/TIMEid_/PAGE; slowly, one at a time; texts are never republished | `research/past_news.py`, `data/past_news` |

**Loaded:** holdings of big US funds, third quarter of 2013 to 2017 (SEC form 13F, free and official, `research/fund_holdings_data.py`, `data/fund_holdings`); the SEC's lists of undelivered shares also translate share numbers (CUSIP) into short names.
**Not tried yet:** bets of big traders in futures
(CFTC: files are open, but free futures prices are missing; the collection paperswithbacktest is locked), Google searches (no free official source).
**Loaded and tested:** number and tone of the world's newspaper articles per day about 12 coins, share markets and inflation (GDELT, data.gdeltproject.org/gkg, free, files from 2013, each with the time it came out; August 2017 to 29 December 2026 in `data/news_mood.npz`), `research/news_mood.py`, plan in `findings.md`, "The mood of the world's news".
**Loaded and tested:** readers per day of the Wikipedia pages Bitcoin and Ethereum since 2017 (wikimedia.org page views API, no key, CC0), `research/attention.py`, `data/attention.npz`.
**Loaded and tested:** trading notices of Upbit, Korea's largest exchange (new coins, warnings, removals), 855 since October 2017 with exact times (api-manager.upbit.com/api/v1/announcements, public, no key; load one page a second, `research/korea_notices.py load`, `data/announcements/upbit.json`, do not republish). Binance's own notices exist too, but its robots.txt forbids programs on that path.
**Loaded and tested:** the first hour in which each coin was traded at Bithumb (api.bithumb.com/v1/candles, won) and Coinbase (api.exchange.coinbase.com/products/X/candles, dollars), 2021 to 10 February 2025, official public interfaces without a key, `research/first_trades.py`, `data/announcements/`. Bithumb's old notices cannot be loaded (its page refuses programs, feed-api.bithumb.com/v1/notices gives the last five only).
