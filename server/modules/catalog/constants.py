"""Currency ids and the Depot > Convert classify the client sends."""

YUANBAO = 2   # const.MallCurrencyType.YUANBAO (diamonds)
GP = 1        # const.MallCurrencyType.GP (coins; extract/hallprop_prices.json currency_types)
CLOTHING_CHIPS = 4       # blue clothing shards (Convert UI chip)
COLOUR_DIAMOND = 9       # colour diamonds
HONOR_CHIPS = 10         # purple honor shards (Convert UI chip on legendary outfits)
TREASURE_MAP = 22        # treasure maps some appearances decompose into
# Currencies Convert Repeats stores on the account, in client id order.
STORED_CONVERT_CURRENCIES = (CLOTHING_CHIPS, COLOUR_DIAMOND, HONOR_CHIPS, TREASURE_MAP)
CONVERT_APPEARANCE_CLASSIFY = 1907  # queryAvailableConvertItem arg from Depot > Convert repeats
