"""Which coins the traders learn from.

Rule: every coin Binance listed against USDT before 2020, except stablecoins. Coins that later died or
were delisted are kept on purpose. Learning only from survivors teaches that every crash recovers.
"""

_LISTED_BEFORE_2020 = """
BTC ETH BNB BCC NEO LTC QTUM ADA XRP EOS IOTA XLM ONT TRX ETC ICX VEN NULS VET BCHSV BCHABC LINK WAVES BTT
ONG HOT ZIL ZRX FET BAT XMR ZEC IOST CELR DASH NANO OMG THETA ENJ MITH MATIC ATOM TFUEL ONE FTM ALGO GTO ERD
DOGE DUSK ANKR WIN COS NPXS COCOS MTL TOMO PERL STORM MFT DOCK KEY FUN WAN DENT CVC CHZ BAND BEAM XTZ HC REN
RVN HBAR NKN KAVA STX ARPA IOTX RLC MCO CTXC BCH TROY VITE FTT
"""
TRAINING_SYMBOLS = tuple(f"{coin}USDT" for coin in _LISTED_BEFORE_2020.split())
