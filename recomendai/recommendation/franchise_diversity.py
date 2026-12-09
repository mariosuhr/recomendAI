"""Keep known franchises from taking over the start of a Mainstream ranking."""

from collections import Counter
from itertools import chain, islice


# Canonical Letterboxd IDs. A franchise can span multiple TMDB collections.
_FRANCHISES = {
    "star-wars": (
        "star-wars", "the-empire-strikes-back", "return-of-the-jedi",
        "star-wars-episode-i-the-phantom-menace",
        "star-wars-episode-ii-attack-of-the-clones",
        "star-wars-episode-iii-revenge-of-the-sith",
        "star-wars-the-force-awakens", "star-wars-the-last-jedi",
        "star-wars-the-rise-of-skywalker", "rogue-one-a-star-wars-story",
        "solo-a-star-wars-story", "star-wars-the-clone-wars", "the-mandalorian-and-grogu",
    ),
    "wizarding-world": (
        "harry-potter-and-the-philosophers-stone", "harry-potter-and-the-chamber-of-secrets",
        "harry-potter-and-the-prisoner-of-azkaban", "harry-potter-and-the-goblet-of-fire",
        "harry-potter-and-the-order-of-the-phoenix", "harry-potter-and-the-half-blood-prince",
        "harry-potter-and-the-deathly-hallows-part-1", "harry-potter-and-the-deathly-hallows-part-2",
        "fantastic-beasts-and-where-to-find-them", "fantastic-beasts-the-crimes-of-grindelwald",
        "fantastic-beasts-the-secrets-of-dumbledore",
    ),
    "middle-earth": (
        "the-lord-of-the-rings", "the-lord-of-the-rings-the-fellowship-of-the-ring",
        "the-lord-of-the-rings-the-two-towers", "the-lord-of-the-rings-the-return-of-the-king",
        "the-lord-of-the-rings-the-war-of-the-rohirrim", "the-hobbit-an-unexpected-journey",
        "the-hobbit-the-desolation-of-smaug", "the-hobbit-the-battle-of-the-five-armies",
    ),
    "evangelion": (
        "neon-genesis-evangelion-the-end-of-evangelion", "neon-genesis-evangelion-death-and-rebirth",
        "evangelion-death-true", "evangelion-10-you-are-not-alone", "evangelion-20-you-can-not-advance",
        "evangelion-30-you-can-not-redo", "evangelion-3010-thrice-upon-a-time",
    ),
    "attack-on-titan": (
        "attack-on-titan", "attack-on-titan-chronicle", "attack-on-titan-crimson-bow-and-arrow",
        "attack-on-titan-the-final-chapters-special-1-2023", "attack-on-titan-the-final-chapters-special-2",
        "attack-on-titan-the-last-attack", "attack-on-titan-the-roar-of-awakening",
        "attack-on-titan-wings-of-freedom",
    ),
    "toy-story": ("toy-story", "toy-story-2", "toy-story-3", "toy-story-4", "toy-story-5", "lightyear"),
    "the-chaos-class": (
        "the-chaos-class", "the-chaos-class-failed-the-class", "the-chaos-class-is-on-vacation",
        "the-chaos-class-is-waking-up",
    ),
    "the-princess-diaries": ("the-princess-diaries", "the-princess-diaries-2-royal-engagement"),
    "how-to-train-your-dragon": (
        "how-to-train-your-dragon", "how-to-train-your-dragon-2", "how-to-train-your-dragon-2025",
        "how-to-train-your-dragon-homecoming", "how-to-train-your-dragon-the-hidden-world",
    ),
    "bbc-sherlock": (
        "sherlock-a-scandal-in-belgravia", "sherlock-a-study-in-pink", "sherlock-his-last-vow",
        "sherlock-the-abominable-bride", "sherlock-the-blind-banker", "sherlock-the-empty-hearse",
        "sherlock-the-final-problem", "sherlock-the-great-game", "sherlock-the-hounds-of-baskerville",
        "sherlock-the-lying-detective", "sherlock-the-reichenbach-fall", "sherlock-the-sign-of-three",
        "sherlock-the-six-thatchers",
    ),
}
_FRANCHISE_BY_SLUG = {
    slug: franchise for franchise, slugs in _FRANCHISES.items() for slug in slugs
}


def franchise_key(movie):
    franchise = _FRANCHISE_BY_SLUG.get(movie["id"])
    if franchise is not None:
        return ("franchise", franchise)
    collection = movie.get("tmdb_collection_id")
    if type(collection) is int and collection > 0:
        return ("tmdb_collection", collection)
    return None


def diversify_ranking(ranked, franchises, limit):
    """Defer titles until they can fit their franchise quota, in score order."""
    selected = []
    counts = Counter()
    remaining = iter(ranked)
    for end, quota in ((3, 1), (10, 2)):
        deferred = []
        while len(selected) < min(end, limit):
            index = next(remaining, None)
            if index is None:
                return selected
            franchise = franchises[index]
            if franchise is not None:
                if counts[franchise] >= quota:
                    deferred.append(index)
                    continue
                counts[franchise] += 1
            selected.append(index)
        remaining = chain(deferred, remaining)
    selected.extend(islice(remaining, limit - len(selected)))
    return selected
