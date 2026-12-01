"""Static game knowledge (structure, not tuned numbers): which hand a planet levels, relative values of vouchers, tags
and consumables in $-equivalents at Gold stake on the Black Deck (3 hands, 2 discards). Each table is scaled by one
tunable weight in params.SPEC."""

PLANET_HAND = {
    "c_mercury": "Pair", "c_venus": "Three of a Kind", "c_earth": "Full House", "c_mars": "Four of a Kind",
    "c_jupiter": "Flush", "c_saturn": "Straight", "c_uranus": "Two Pair", "c_neptune": "Straight Flush",
    "c_pluto": "High Card", "c_planet_x": "Five of a Kind", "c_ceres": "Flush House", "c_eris": "Flush Five",
}

# Gold/Black: +1 hand (Grabber/Nacho Tong) is +33% hands; Hieroglyph/Petroglyph cost a hand/discard of 3/2.
VOUCHER_VALUE = {
    "v_grabber": 28, "v_nacho_tong": 24, "v_wasteful": 12, "v_recyclomancy": 10, "v_antimatter": 22,
    "v_paint_brush": 14, "v_palette": 12, "v_overstock_norm": 10, "v_overstock_plus": 8, "v_clearance_sale": 8,
    "v_liquidation": 6, "v_hone": 3, "v_glow_up": 3, "v_reroll_surplus": 5, "v_reroll_glut": 4, "v_crystal_ball": 2,
    "v_omen_globe": 1, "v_telescope": 5, "v_observatory": 7, "v_planet_merchant": 3, "v_planet_tycoon": 2,
    "v_tarot_merchant": 1, "v_tarot_tycoon": 1, "v_seed_money": 4, "v_money_tree": 4, "v_blank": 0,
    "v_magic_trick": 0, "v_illusion": 0, "v_hieroglyph": -15, "v_petroglyph": -15, "v_directors_cut": 1,
    "v_retcon": 1,
}

# tag value in $ (tag_economy / tag_skip / tag_investment are computed from the state in strategy.tag_value)
TAG_VALUE = {
    "tag_negative": 14, "tag_rare": 12, "tag_polychrome": 9, "tag_holo": 6, "tag_foil": 4, "tag_uncommon": 7,
    "tag_buffoon": 8, "tag_meteor": 6, "tag_charm": 5, "tag_ethereal": 3, "tag_standard": 2, "tag_voucher": 9,
    "tag_coupon": 6, "tag_double": 6, "tag_d_six": 4, "tag_top_up": 4, "tag_orbital": 6, "tag_handy": 4,
    "tag_garbage": 3, "tag_juggle": 2, "tag_boss": 1,
}

# tags that pay before the next blind: the only ones skipped for (GOLD_ANALYSIS rule 12: later-paying tags lost runs)
TAG_NOW = {"tag_buffoon", "tag_top_up", "tag_economy", "tag_charm", "tag_meteor", "tag_ethereal", "tag_standard",
           "tag_orbital", "tag_handy", "tag_garbage", "tag_skip", "tag_d_six", "tag_coupon"}

# economy jokers: approximate $/round on a 3-hand / 2-discard round
ECON_PER_ROUND = {
    "Golden Joker": 4, "Rocket": 2, "Cloud 9": 3, "Delayed Gratification": 3, "To the Moon": 2, "Egg": 2,
    "Gift Card": 2, "Business Card": 1.5, "Faceless Joker": 1.5, "Reserved Parking": 1.5, "Mail-In Rebate": 1,
    "Satellite": 1.5, "Trading Card": 1.5, "Rough Gem": 1.5, "Golden Ticket": 1, "Matador": 1, "Bull": 0,
    "Credit Card": 0, "Chaos the Clown": 1, "Astronomer": 1, "Bootstraps": 0,
}

# pack-card / held-consumable values ($) of tarots that are used without targets or with rule-based targets
TAROT_VALUE = {
    "c_empress": 4, "c_heirophant": 3, "c_chariot": 4, "c_justice": 4, "c_devil": 3, "c_magician": 3, "c_tower": 0,
    "c_lovers": 1, "c_strength": 2, "c_death": 4, "c_hanged_man": 4, "c_star": 1, "c_moon": 1, "c_sun": 1,
    "c_world": 1, "c_high_priestess": 6, "c_emperor": 3, "c_judgement": 7, "c_wheel_of_fortune": 3, "c_fool": 1,
    "c_hermit": 0, "c_temperance": 0,  # computed from money / joker sell values
}
SPECTRAL_VALUE = {
    "c_black_hole": 14, "c_soul": 25, "c_wraith": 8, "c_immolate": 9, "c_aura": 3, "c_talisman": 3,
    "c_deja_vu": 4, "c_trance": 1, "c_medium": 1, "c_cryptid": 2, "c_familiar": 1, "c_grim": 1, "c_incantation": 1,
    "c_ectoplasm": 2, "c_sigil": 0, "c_ouija": -5, "c_hex": -5, "c_ankh": -5,
}
SUIT_TAROT = {"c_star": "Diamonds", "c_moon": "Clubs", "c_sun": "Hearts", "c_world": "Spades"}
ENHANCE_TAROT = {"c_empress": 2, "c_heirophant": 2, "c_chariot": 1, "c_justice": 1, "c_devil": 1, "c_magician": 2,
                 "c_lovers": 1, "c_tower": 1}
# standard-pack playing card values ($)
ENH_VALUE = {"m_glass": 4, "m_steel": 4, "m_mult": 2, "m_bonus": 1, "m_lucky": 2, "m_gold": 2, "m_wild": 1,
             "m_stone": 0}
SEAL_VALUE = {"Red": 4, "Gold": 3, "Blue": 2, "Purple": 1}
EDITION_VALUE = {"polychrome": 5, "holo": 3, "foil": 2}

_FACES = {"Jack", "Queen", "King"}
# boss blinds whose rule removes cards from scoring: the headroom estimate deals from the deck without them
BOSS_DROP = {
    "The Plant": lambda c: c.get("rank") in _FACES,
    "The Club": lambda c: c.get("suit") == "Clubs", "The Goad": lambda c: c.get("suit") == "Spades",
    "The Window": lambda c: c.get("suit") == "Diamonds", "The Head": lambda c: c.get("suit") == "Hearts",
}

RANKV = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9, "10": 10, "Jack": 11, "Queen": 12,
         "King": 13, "Ace": 14}
